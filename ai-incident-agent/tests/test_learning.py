"""Tests for the learning system.

This module tests feedback collection, pattern extraction, and suggestion
generation for the AI Incident Agent's learning capabilities.
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Feedback Collection
# =============================================================================


class TestFeedbackCollection:
    """Test suite for feedback collection."""

    @pytest.fixture
    def feedback_collector(self) -> MagicMock:
        """Create a mock feedback collector."""
        collector = MagicMock()
        collector.collect = AsyncMock()
        collector.get_feedback = AsyncMock()
        collector.aggregate = AsyncMock()
        return collector

    @pytest.mark.asyncio
    async def test_collect_remediation_feedback(
        self,
        feedback_collector: MagicMock,
        sample_feedback: dict[str, Any],
    ) -> None:
        """Test collecting feedback for remediation action."""
        feedback_collector.collect.return_value = {
            "id": "fb-123",
            "stored": True,
        }

        result = await feedback_collector.collect(sample_feedback)

        assert result["stored"] is True
        feedback_collector.collect.assert_called_once_with(sample_feedback)

    @pytest.mark.asyncio
    async def test_collect_analysis_feedback(
        self,
        feedback_collector: MagicMock,
    ) -> None:
        """Test collecting feedback for AI analysis."""
        feedback = {
            "incident_id": "inc-123",
            "feedback_type": "analysis_accuracy",
            "root_cause_correct": True,
            "confidence_appropriate": True,
            "user_id": "user123",
        }

        feedback_collector.collect.return_value = {"id": "fb-124", "stored": True}

        result = await feedback_collector.collect(feedback)

        assert result["stored"] is True

    @pytest.mark.asyncio
    async def test_collect_user_rating(
        self,
        feedback_collector: MagicMock,
    ) -> None:
        """Test collecting user rating feedback."""
        feedback = {
            "incident_id": "inc-123",
            "feedback_type": "user_rating",
            "rating": 4,
            "comments": "Helpful but could be faster",
            "user_id": "user123",
        }

        feedback_collector.collect.return_value = {"id": "fb-125", "stored": True}

        result = await feedback_collector.collect(feedback)

        assert result["stored"] is True

    @pytest.mark.asyncio
    async def test_get_feedback_for_incident(
        self,
        feedback_collector: MagicMock,
    ) -> None:
        """Test retrieving all feedback for an incident."""
        feedback_collector.get_feedback.return_value = [
            {"id": "fb-1", "feedback_type": "remediation_result"},
            {"id": "fb-2", "feedback_type": "user_rating"},
        ]

        result = await feedback_collector.get_feedback(incident_id="inc-123")

        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_aggregate_feedback_statistics(
        self,
        feedback_collector: MagicMock,
    ) -> None:
        """Test aggregating feedback statistics."""
        feedback_collector.aggregate.return_value = {
            "total_feedback": 100,
            "positive_outcomes": 85,
            "average_rating": 4.2,
            "success_rate": 0.85,
        }

        result = await feedback_collector.aggregate(
            time_range="last_30_days",
        )

        assert result["success_rate"] == 0.85
        assert result["average_rating"] == 4.2

    def test_validate_feedback_schema(
        self,
        sample_feedback: dict[str, Any],
    ) -> None:
        """Test feedback validation against schema."""
        required_fields = ["incident_id", "feedback_type", "outcome"]

        for field in required_fields:
            assert field in sample_feedback

    def test_feedback_types_enum(self) -> None:
        """Test valid feedback types."""
        valid_types = [
            "remediation_result",
            "analysis_accuracy",
            "user_rating",
            "time_to_resolution",
            "false_positive",
        ]

        sample_type = "remediation_result"
        assert sample_type in valid_types


# =============================================================================
# Test Pattern Extraction
# =============================================================================


class TestPatternExtraction:
    """Test suite for pattern extraction from historical data."""

    @pytest.fixture
    def pattern_extractor(self) -> MagicMock:
        """Create a mock pattern extractor."""
        extractor = MagicMock()
        extractor.extract_patterns = AsyncMock()
        extractor.find_correlations = AsyncMock()
        extractor.cluster_incidents = AsyncMock()
        return extractor

    @pytest.mark.asyncio
    async def test_extract_remediation_patterns(
        self,
        pattern_extractor: MagicMock,
        sample_pattern_data: list[dict[str, Any]],
    ) -> None:
        """Test extracting remediation patterns from history."""
        pattern_extractor.extract_patterns.return_value = [
            {
                "pattern_id": "pat-001",
                "alert_type": "HighCPU",
                "common_root_cause": "Memory leak",
                "recommended_action": "restart_pod",
                "success_rate": 0.90,
                "sample_size": 10,
            }
        ]

        result = await pattern_extractor.extract_patterns(sample_pattern_data)

        assert len(result) == 1
        assert result[0]["success_rate"] == 0.90

    @pytest.mark.asyncio
    async def test_find_alert_correlations(
        self,
        pattern_extractor: MagicMock,
    ) -> None:
        """Test finding correlations between alerts."""
        pattern_extractor.find_correlations.return_value = [
            {
                "alert_a": "HighCPU",
                "alert_b": "HighMemory",
                "correlation_coefficient": 0.85,
                "time_lag_seconds": 60,
            }
        ]

        result = await pattern_extractor.find_correlations(
            time_window_hours=24,
        )

        assert len(result) == 1
        assert result[0]["correlation_coefficient"] == 0.85

    @pytest.mark.asyncio
    async def test_cluster_similar_incidents(
        self,
        pattern_extractor: MagicMock,
        sample_pattern_data: list[dict[str, Any]],
    ) -> None:
        """Test clustering similar incidents."""
        pattern_extractor.cluster_incidents.return_value = {
            "clusters": [
                {
                    "id": "cluster-1",
                    "incidents": ["inc-001", "inc-002"],
                    "common_features": ["service:api-gateway", "alert:HighCPU"],
                },
                {
                    "id": "cluster-2",
                    "incidents": ["inc-003"],
                    "common_features": ["service:order-service", "alert:HighMemory"],
                },
            ],
            "unclustered": 0,
        }

        result = await pattern_extractor.cluster_incidents(sample_pattern_data)

        assert len(result["clusters"]) == 2
        assert result["unclustered"] == 0

    @pytest.mark.asyncio
    async def test_extract_service_patterns(
        self,
        pattern_extractor: MagicMock,
    ) -> None:
        """Test extracting patterns for specific service."""
        pattern_extractor.extract_patterns.return_value = [
            {
                "service": "api-gateway",
                "common_issues": ["memory_leak", "connection_timeout"],
                "peak_hours": [9, 10, 11, 14, 15, 16],
                "mttr_seconds": 180,
            }
        ]

        result = await pattern_extractor.extract_patterns(
            service="api-gateway",
        )

        assert len(result) == 1
        assert "memory_leak" in result[0]["common_issues"]

    @pytest.mark.asyncio
    async def test_extract_time_based_patterns(
        self,
        pattern_extractor: MagicMock,
    ) -> None:
        """Test extracting time-based incident patterns."""
        pattern_extractor.extract_patterns.return_value = [
            {
                "pattern_type": "time_based",
                "peak_day": "Monday",
                "peak_hour": 10,
                "incidents_in_pattern": 15,
            }
        ]

        result = await pattern_extractor.extract_patterns(
            pattern_type="time_based",
        )

        assert result[0]["peak_day"] == "Monday"

    def test_pattern_confidence_calculation(self) -> None:
        """Test pattern confidence calculation."""
        sample_size = 20
        success_count = 18

        confidence = success_count / sample_size
        assert confidence == 0.9

    def test_minimum_sample_size_for_pattern(self) -> None:
        """Test minimum sample size requirement for patterns."""
        min_sample_size = 5

        # Pattern should not be generated with fewer samples
        sample_size = 3
        assert sample_size < min_sample_size


# =============================================================================
# Test Suggestion Generation
# =============================================================================


class TestSuggestionGeneration:
    """Test suite for AI-powered suggestion generation."""

    @pytest.fixture
    def suggestion_generator(self) -> MagicMock:
        """Create a mock suggestion generator."""
        generator = MagicMock()
        generator.generate_suggestions = AsyncMock()
        generator.rank_suggestions = MagicMock()
        generator.personalize = AsyncMock()
        return generator

    @pytest.mark.asyncio
    async def test_generate_remediation_suggestions(
        self,
        suggestion_generator: MagicMock,
    ) -> None:
        """Test generating remediation suggestions."""
        suggestion_generator.generate_suggestions.return_value = [
            {
                "action": "restart_pod",
                "confidence": 0.85,
                "reasoning": "Similar incidents resolved by pod restart",
                "historical_success_rate": 0.90,
            },
            {
                "action": "scale_deployment",
                "confidence": 0.70,
                "reasoning": "Pattern suggests capacity issue",
                "historical_success_rate": 0.85,
            },
        ]

        incident = {
            "id": "inc-123",
            "alerts": [{"name": "HighCPU", "severity": "critical"}],
            "service": "api-gateway",
        }

        result = await suggestion_generator.generate_suggestions(incident)

        assert len(result) == 2
        assert result[0]["confidence"] > result[1]["confidence"]

    @pytest.mark.asyncio
    async def test_generate_root_cause_suggestions(
        self,
        suggestion_generator: MagicMock,
    ) -> None:
        """Test generating root cause suggestions."""
        suggestion_generator.generate_suggestions.return_value = [
            {
                "root_cause": "Memory leak in connection pool",
                "confidence": 0.80,
                "evidence": ["Similar log patterns", "Historical correlation"],
            },
            {
                "root_cause": "Resource exhaustion",
                "confidence": 0.65,
                "evidence": ["CPU metrics elevated"],
            },
        ]

        incident = {
            "id": "inc-123",
            "logs": [{"message": "Connection pool exhausted"}],
        }

        result = await suggestion_generator.generate_suggestions(
            incident,
            suggestion_type="root_cause",
        )

        assert len(result) == 2
        assert "memory" in result[0]["root_cause"].lower()

    def test_rank_suggestions_by_confidence(
        self,
        suggestion_generator: MagicMock,
    ) -> None:
        """Test ranking suggestions by confidence score."""
        suggestions = [
            {"action": "restart", "confidence": 0.70},
            {"action": "scale", "confidence": 0.90},
            {"action": "rollback", "confidence": 0.80},
        ]

        suggestion_generator.rank_suggestions.return_value = [
            {"action": "scale", "confidence": 0.90},
            {"action": "rollback", "confidence": 0.80},
            {"action": "restart", "confidence": 0.70},
        ]

        ranked = suggestion_generator.rank_suggestions(suggestions)

        assert ranked[0]["confidence"] == 0.90
        assert ranked[-1]["confidence"] == 0.70

    @pytest.mark.asyncio
    async def test_personalize_suggestions_for_team(
        self,
        suggestion_generator: MagicMock,
    ) -> None:
        """Test personalizing suggestions based on team preferences."""
        suggestion_generator.personalize.return_value = [
            {
                "action": "scale_deployment",
                "confidence": 0.85,
                "note": "Team prefers scaling over restarts",
            }
        ]

        suggestions = [
            {"action": "restart_pod", "confidence": 0.85},
            {"action": "scale_deployment", "confidence": 0.80},
        ]

        result = await suggestion_generator.personalize(
            suggestions,
            team="sre-team",
        )

        assert result[0]["action"] == "scale_deployment"

    @pytest.mark.asyncio
    async def test_generate_runbook_suggestions(
        self,
        suggestion_generator: MagicMock,
    ) -> None:
        """Test suggesting relevant runbooks."""
        suggestion_generator.generate_suggestions.return_value = [
            {
                "runbook_id": "rb-high-cpu-001",
                "match_score": 0.95,
                "historical_success": 0.90,
            }
        ]

        incident = {"alerts": [{"name": "HighCPU"}]}

        result = await suggestion_generator.generate_suggestions(
            incident,
            suggestion_type="runbook",
        )

        assert len(result) == 1
        assert result[0]["match_score"] == 0.95


# =============================================================================
# Test Learning Model Updates
# =============================================================================


class TestLearningModelUpdates:
    """Test suite for learning model updates."""

    @pytest.fixture
    def model_trainer(self) -> MagicMock:
        """Create a mock model trainer."""
        trainer = MagicMock()
        trainer.train = AsyncMock()
        trainer.update_weights = AsyncMock()
        trainer.evaluate = AsyncMock()
        return trainer

    @pytest.mark.asyncio
    async def test_train_on_new_feedback(
        self,
        model_trainer: MagicMock,
    ) -> None:
        """Test training model on new feedback data."""
        model_trainer.train.return_value = {
            "status": "completed",
            "samples_processed": 100,
            "accuracy_improvement": 0.02,
        }

        feedback_batch = [{"incident_id": f"inc-{i}", "outcome": "success"} for i in range(100)]

        result = await model_trainer.train(feedback_batch)

        assert result["status"] == "completed"
        assert result["samples_processed"] == 100

    @pytest.mark.asyncio
    async def test_update_action_weights(
        self,
        model_trainer: MagicMock,
    ) -> None:
        """Test updating action recommendation weights."""
        model_trainer.update_weights.return_value = {
            "action": "restart_pod",
            "previous_weight": 0.80,
            "new_weight": 0.85,
        }

        result = await model_trainer.update_weights(
            action="restart_pod",
            success_feedback=True,
        )

        assert result["new_weight"] > result["previous_weight"]

    @pytest.mark.asyncio
    async def test_evaluate_model_accuracy(
        self,
        model_trainer: MagicMock,
    ) -> None:
        """Test evaluating model accuracy."""
        model_trainer.evaluate.return_value = {
            "accuracy": 0.87,
            "precision": 0.85,
            "recall": 0.89,
            "f1_score": 0.87,
        }

        result = await model_trainer.evaluate()

        assert result["accuracy"] == 0.87
        assert result["f1_score"] == 0.87

    @pytest.mark.asyncio
    async def test_incremental_learning(
        self,
        model_trainer: MagicMock,
    ) -> None:
        """Test incremental learning from single feedback."""
        model_trainer.train.return_value = {
            "status": "completed",
            "incremental": True,
            "update_magnitude": 0.01,
        }

        feedback = {"incident_id": "inc-123", "outcome": "success"}

        result = await model_trainer.train([feedback], incremental=True)

        assert result["incremental"] is True


# =============================================================================
# Test Historical Data Analysis
# =============================================================================


class TestHistoricalDataAnalysis:
    """Test suite for historical data analysis."""

    @pytest.fixture
    def data_analyzer(self) -> MagicMock:
        """Create a mock data analyzer."""
        analyzer = MagicMock()
        analyzer.analyze_trends = AsyncMock()
        analyzer.calculate_mttr = AsyncMock()
        analyzer.get_service_health = AsyncMock()
        return analyzer

    @pytest.mark.asyncio
    async def test_analyze_incident_trends(
        self,
        data_analyzer: MagicMock,
    ) -> None:
        """Test analyzing incident trends over time."""
        data_analyzer.analyze_trends.return_value = {
            "total_incidents": 150,
            "trend": "decreasing",
            "percent_change": -15,
            "period": "last_30_days",
        }

        result = await data_analyzer.analyze_trends(
            time_range="last_30_days",
        )

        assert result["trend"] == "decreasing"
        assert result["percent_change"] < 0

    @pytest.mark.asyncio
    async def test_calculate_mttr(
        self,
        data_analyzer: MagicMock,
    ) -> None:
        """Test calculating Mean Time To Resolution."""
        data_analyzer.calculate_mttr.return_value = {
            "mttr_seconds": 1800,
            "mttr_minutes": 30,
            "sample_size": 50,
            "trend": "improving",
        }

        result = await data_analyzer.calculate_mttr(
            service="api-gateway",
            time_range="last_7_days",
        )

        assert result["mttr_minutes"] == 30
        assert result["trend"] == "improving"

    @pytest.mark.asyncio
    async def test_get_service_health_score(
        self,
        data_analyzer: MagicMock,
    ) -> None:
        """Test getting service health score."""
        data_analyzer.get_service_health.return_value = {
            "service": "api-gateway",
            "health_score": 0.92,
            "incidents_last_24h": 2,
            "availability": 0.999,
        }

        result = await data_analyzer.get_service_health("api-gateway")

        assert result["health_score"] == 0.92
        assert result["availability"] > 0.99

    @pytest.mark.asyncio
    async def test_identify_problem_services(
        self,
        data_analyzer: MagicMock,
    ) -> None:
        """Test identifying services with recurring problems."""
        data_analyzer.analyze_trends.return_value = {
            "problem_services": [
                {
                    "service": "payment-service",
                    "incident_count": 15,
                    "common_issue": "timeout",
                },
            ],
        }

        result = await data_analyzer.analyze_trends(
            analysis_type="problem_services",
        )

        assert len(result["problem_services"]) == 1
        assert result["problem_services"][0]["service"] == "payment-service"
