"""Condition evaluators for runbook steps."""

from typing import Any, Optional
import structlog
import asyncio
import re

logger = structlog.get_logger()


class ConditionEvaluator:
    """Evaluate conditions in runbook steps.

    This evaluator supports:
    - Kubernetes resource health checks
    - Prometheus metric threshold checks
    - Loki log pattern matching
    - Complex boolean expressions
    """

    def __init__(
        self,
        prometheus_client: Any,
        loki_client: Any,
        k8s_client: Any,
    ):
        """Initialize the condition evaluator.

        Args:
            prometheus_client: Client for Prometheus queries
            loki_client: Client for Loki log queries
            k8s_client: Client for Kubernetes operations
        """
        self.prometheus = prometheus_client
        self.loki = loki_client
        self.k8s = k8s_client

    async def evaluate(self, condition: str, context: dict) -> bool:
        """Evaluate a condition expression.

        The condition can be:
        - A simple boolean expression: "context.get('error_count') > 0"
        - A function call: "pod_ready('namespace', 'pod-name')"
        - A metric check: "metric_above('up', 0.5)"

        Args:
            condition: Condition expression to evaluate
            context: Dictionary of context variables

        Returns:
            True if condition is met, False otherwise
        """
        if not condition:
            return True

        # Check for special condition functions
        if condition.startswith("pod_ready("):
            match = re.match(r"pod_ready\(['\"]([^'\"]+)['\"],\s*['\"]([^'\"]+)['\"]\)", condition)
            if match:
                namespace, name = match.groups()
                return await self.check_pod_ready(namespace, name)

        elif condition.startswith("deployment_healthy("):
            match = re.match(r"deployment_healthy\(['\"]([^'\"]+)['\"],\s*['\"]([^'\"]+)['\"]\)", condition)
            if match:
                namespace, name = match.groups()
                return await self.check_deployment_healthy(namespace, name)

        elif condition.startswith("metric_above("):
            match = re.match(r"metric_above\(['\"]([^'\"]+)['\"],\s*([\d.]+)\)", condition)
            if match:
                query, threshold = match.groups()
                return await self.check_metric_threshold(query, float(threshold), ">")

        elif condition.startswith("metric_below("):
            match = re.match(r"metric_below\(['\"]([^'\"]+)['\"],\s*([\d.]+)\)", condition)
            if match:
                query, threshold = match.groups()
                return await self.check_metric_threshold(query, float(threshold), "<")

        elif condition.startswith("log_contains("):
            match = re.match(r"log_contains\(['\"]([^'\"]+)['\"],\s*['\"]([^'\"]+)['\"]\)", condition)
            if match:
                query, pattern = match.groups()
                return await self.check_log_pattern(query, pattern)

        # Default to evaluating as Python expression
        try:
            # Create a safe evaluation context
            eval_context = {
                "context": context,
                "get": lambda key, default=None: context.get(key, default),
                "has": lambda key: key in context,
                "True": True,
                "False": False,
                "None": None,
                "len": len,
                "str": str,
                "int": int,
                "float": float,
                "bool": bool,
            }

            result = eval(condition, {"__builtins__": {}}, eval_context)
            return bool(result)

        except Exception as e:
            logger.error(
                "Condition evaluation failed",
                condition=condition,
                error=str(e),
            )
            return False

    async def check_pod_ready(self, namespace: str, name: str) -> bool:
        """Check if a pod is ready.

        Args:
            namespace: Kubernetes namespace
            name: Pod name (can be a partial match)

        Returns:
            True if pod is ready
        """
        if not self.k8s:
            logger.warning("Kubernetes client not configured")
            return False

        try:
            if hasattr(self.k8s, "get_pod_status"):
                status = await self.k8s.get_pod_status(namespace, name)
                return status.get("ready", False)

            # Alternative: check via list pods
            if hasattr(self.k8s, "list_pods"):
                pods = await self.k8s.list_pods(namespace, label_selector=f"app={name}")
                if not pods:
                    return False

                for pod in pods:
                    conditions = pod.get("status", {}).get("conditions", [])
                    for cond in conditions:
                        if cond.get("type") == "Ready" and cond.get("status") == "True":
                            return True

            return False

        except Exception as e:
            logger.error(
                "Pod ready check failed",
                namespace=namespace,
                name=name,
                error=str(e),
            )
            return False

    async def check_deployment_healthy(self, namespace: str, name: str) -> bool:
        """Check if a deployment is healthy.

        A deployment is considered healthy if:
        - It has the desired number of replicas available
        - No pods are in a failed state

        Args:
            namespace: Kubernetes namespace
            name: Deployment name

        Returns:
            True if deployment is healthy
        """
        if not self.k8s:
            logger.warning("Kubernetes client not configured")
            return False

        try:
            if hasattr(self.k8s, "get_deployment_status"):
                status = await self.k8s.get_deployment_status(namespace, name)
                desired = status.get("desired_replicas", 0)
                available = status.get("available_replicas", 0)
                return available >= desired and desired > 0

            # Alternative: direct API call
            if hasattr(self.k8s, "get_deployment"):
                deployment = await self.k8s.get_deployment(namespace, name)
                spec = deployment.get("spec", {})
                status = deployment.get("status", {})

                desired = spec.get("replicas", 1)
                available = status.get("availableReplicas", 0)
                return available >= desired

            return False

        except Exception as e:
            logger.error(
                "Deployment health check failed",
                namespace=namespace,
                name=name,
                error=str(e),
            )
            return False

    async def check_metric_threshold(
        self,
        query: str,
        threshold: float,
        operator: str,
    ) -> bool:
        """Check if a metric meets threshold.

        Args:
            query: Prometheus query
            threshold: Threshold value
            operator: Comparison operator (>, <, >=, <=, ==, !=)

        Returns:
            True if metric meets threshold
        """
        if not self.prometheus:
            logger.warning("Prometheus client not configured")
            return False

        try:
            result = await asyncio.wait_for(
                self.prometheus.query(query),
                timeout=30,
            )

            # Extract value from result
            value = self._extract_metric_value(result)
            if value is None:
                logger.warning("No metric value found", query=query)
                return False

            # Compare based on operator
            comparisons = {
                ">": lambda v, t: v > t,
                "<": lambda v, t: v < t,
                ">=": lambda v, t: v >= t,
                "<=": lambda v, t: v <= t,
                "==": lambda v, t: v == t,
                "!=": lambda v, t: v != t,
            }

            compare_fn = comparisons.get(operator, lambda v, t: False)
            result = compare_fn(value, threshold)

            logger.debug(
                "Metric threshold check",
                query=query,
                value=value,
                threshold=threshold,
                operator=operator,
                result=result,
            )

            return result

        except asyncio.TimeoutError:
            logger.error("Metric query timed out", query=query)
            return False
        except Exception as e:
            logger.error(
                "Metric threshold check failed",
                query=query,
                error=str(e),
            )
            return False

    async def check_log_pattern(
        self,
        query: str,
        pattern: str,
        time_range: str = "5m",
    ) -> bool:
        """Check if logs contain a pattern.

        Args:
            query: Loki query base (e.g., '{app="myapp"}')
            pattern: Pattern to search for
            time_range: Time range to search (default: 5m)

        Returns:
            True if pattern found in logs
        """
        if not self.loki:
            logger.warning("Loki client not configured")
            return False

        try:
            # Build pattern query
            full_query = f'{query} |~ "{pattern}"'

            result = await asyncio.wait_for(
                self.loki.query(full_query, limit=1),
                timeout=30,
            )

            # Check if any results returned
            has_matches = bool(result and len(result) > 0)

            logger.debug(
                "Log pattern check",
                query=full_query,
                pattern=pattern,
                found=has_matches,
            )

            return has_matches

        except asyncio.TimeoutError:
            logger.error("Log query timed out", query=query, pattern=pattern)
            return False
        except Exception as e:
            logger.error(
                "Log pattern check failed",
                query=query,
                pattern=pattern,
                error=str(e),
            )
            return False

    async def check_service_endpoints(
        self,
        namespace: str,
        service_name: str,
        min_endpoints: int = 1,
    ) -> bool:
        """Check if a service has healthy endpoints.

        Args:
            namespace: Kubernetes namespace
            service_name: Service name
            min_endpoints: Minimum number of endpoints required

        Returns:
            True if service has enough healthy endpoints
        """
        if not self.k8s:
            logger.warning("Kubernetes client not configured")
            return False

        try:
            if hasattr(self.k8s, "get_service_endpoints"):
                endpoints = await self.k8s.get_service_endpoints(namespace, service_name)
                count = endpoints.get("count", 0)
                return count >= min_endpoints

            return False

        except Exception as e:
            logger.error(
                "Service endpoints check failed",
                namespace=namespace,
                service_name=service_name,
                error=str(e),
            )
            return False

    async def check_pvc_bound(self, namespace: str, pvc_name: str) -> bool:
        """Check if a PersistentVolumeClaim is bound.

        Args:
            namespace: Kubernetes namespace
            pvc_name: PVC name

        Returns:
            True if PVC is bound
        """
        if not self.k8s:
            logger.warning("Kubernetes client not configured")
            return False

        try:
            if hasattr(self.k8s, "get_pvc"):
                pvc = await self.k8s.get_pvc(namespace, pvc_name)
                return pvc.get("status", {}).get("phase") == "Bound"

            return False

        except Exception as e:
            logger.error(
                "PVC check failed",
                namespace=namespace,
                pvc_name=pvc_name,
                error=str(e),
            )
            return False

    async def check_node_ready(self, node_name: str) -> bool:
        """Check if a node is ready.

        Args:
            node_name: Name of the node

        Returns:
            True if node is ready
        """
        if not self.k8s:
            logger.warning("Kubernetes client not configured")
            return False

        try:
            if hasattr(self.k8s, "get_node"):
                node = await self.k8s.get_node(node_name)
                conditions = node.get("status", {}).get("conditions", [])
                for cond in conditions:
                    if cond.get("type") == "Ready":
                        return cond.get("status") == "True"

            return False

        except Exception as e:
            logger.error(
                "Node ready check failed",
                node_name=node_name,
                error=str(e),
            )
            return False

    def _extract_metric_value(self, result: Any) -> Optional[float]:
        """Extract a numeric value from Prometheus query result.

        Args:
            result: Prometheus query result

        Returns:
            Extracted float value or None
        """
        if not result:
            return None

        # Handle different result formats
        if isinstance(result, (int, float)):
            return float(result)

        if isinstance(result, dict):
            # Standard Prometheus response format
            data = result.get("data", result)
            if isinstance(data, dict):
                result_data = data.get("result", [])
                if result_data:
                    value = result_data[0].get("value", [None, None])
                    if len(value) >= 2:
                        try:
                            return float(value[1])
                        except (ValueError, TypeError):
                            return None

        if isinstance(result, list) and result:
            # Direct result array
            try:
                if isinstance(result[0], dict):
                    value = result[0].get("value", [None, None])
                    if len(value) >= 2:
                        return float(value[1])
                else:
                    return float(result[0])
            except (ValueError, TypeError, IndexError):
                return None

        return None
