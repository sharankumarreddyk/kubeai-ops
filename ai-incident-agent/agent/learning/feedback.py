"""Feedback collection system for the Incident Learning System.

This module handles collecting, storing, and processing user feedback
on AI-generated incident analysis and remediation suggestions.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol

import structlog

from .models import (
    FeedbackRating,
    FeedbackType,
    LearningConfig,
    ResolutionFeedback,
)

logger = structlog.get_logger(__name__)


class FeedbackStore(Protocol):
    """Protocol for feedback storage backends."""

    async def save_feedback(self, feedback: ResolutionFeedback) -> str:
        """Save feedback and return ID."""
        ...

    async def get_feedback(self, feedback_id: str) -> ResolutionFeedback | None:
        """Get feedback by ID."""
        ...

    async def get_feedback_for_incident(
        self, incident_id: str
    ) -> list[ResolutionFeedback]:
        """Get all feedback for an incident."""
        ...

    async def get_feedback_in_range(
        self,
        start: datetime,
        end: datetime,
        feedback_type: FeedbackType | None = None,
    ) -> list[ResolutionFeedback]:
        """Get feedback in a time range."""
        ...

    async def update_feedback(
        self, feedback_id: str, updates: dict[str, Any]
    ) -> bool:
        """Update existing feedback."""
        ...


class FeedbackPrompt:
    """Generates and manages feedback prompts for users.

    Creates appropriate prompts based on incident context and
    tracks which prompts have been sent/answered.
    """

    def __init__(self, config: LearningConfig) -> None:
        """Initialize feedback prompt generator.

        Args:
            config: Learning system configuration
        """
        self.config = config
        self._pending_prompts: dict[str, dict[str, Any]] = {}
        self._prompt_callbacks: dict[str, Callable] = {}

    def create_resolution_prompt(
        self,
        incident_id: str,
        suggested_root_cause: str | None = None,
        suggested_runbook: str | None = None,
        ai_confidence: float | None = None,
    ) -> dict[str, Any]:
        """Create a feedback prompt for incident resolution.

        Args:
            incident_id: ID of the resolved incident
            suggested_root_cause: AI's suggested root cause
            suggested_runbook: AI's suggested runbook
            ai_confidence: AI's confidence score

        Returns:
            Dictionary containing prompt configuration
        """
        prompt_id = f"prompt-{incident_id}-{datetime.now(timezone.utc).timestamp()}"

        prompt = {
            "id": prompt_id,
            "incident_id": incident_id,
            "type": "resolution_feedback",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (
                datetime.now(timezone.utc) +
                timedelta(seconds=self.config.feedback_timeout_seconds)
            ).isoformat(),
            "questions": [
                {
                    "id": "root_cause_accuracy",
                    "type": FeedbackType.ROOT_CAUSE_ACCURACY.value,
                    "question": "Was the identified root cause correct?",
                    "context": suggested_root_cause,
                    "options": [
                        {"value": FeedbackRating.CORRECT.value, "label": "Yes, correct"},
                        {
                            "value": FeedbackRating.PARTIALLY_CORRECT.value,
                            "label": "Partially correct",
                        },
                        {"value": FeedbackRating.INCORRECT.value, "label": "No, incorrect"},
                    ],
                    "allow_comment": True,
                    "comment_prompt": "What was the actual root cause?",
                },
                {
                    "id": "remediation_effectiveness",
                    "type": FeedbackType.REMEDIATION_EFFECTIVENESS.value,
                    "question": "Did the suggested remediation help resolve the issue?",
                    "options": [
                        {"value": FeedbackRating.CORRECT.value, "label": "Yes, it worked"},
                        {
                            "value": FeedbackRating.PARTIALLY_CORRECT.value,
                            "label": "Partially helped",
                        },
                        {
                            "value": FeedbackRating.INCORRECT.value,
                            "label": "No, didn't help",
                        },
                    ],
                    "allow_comment": True,
                    "comment_prompt": "What remediation actually worked?",
                },
            ],
            "metadata": {
                "ai_confidence": ai_confidence,
                "suggested_root_cause": suggested_root_cause,
                "suggested_runbook": suggested_runbook,
            },
            "required": self.config.require_feedback,
        }

        # Add runbook question if a runbook was suggested
        if suggested_runbook:
            prompt["questions"].append(
                {
                    "id": "runbook_usefulness",
                    "type": FeedbackType.RUNBOOK_USEFULNESS.value,
                    "question": f"Was the runbook '{suggested_runbook}' helpful?",
                    "options": [
                        {"value": FeedbackRating.CORRECT.value, "label": "Yes, helpful"},
                        {
                            "value": FeedbackRating.PARTIALLY_CORRECT.value,
                            "label": "Somewhat helpful",
                        },
                        {
                            "value": FeedbackRating.INCORRECT.value,
                            "label": "Not helpful",
                        },
                    ],
                    "allow_comment": True,
                    "comment_prompt": "Any suggestions for improving the runbook?",
                }
            )

        self._pending_prompts[prompt_id] = prompt
        return prompt

    def create_slack_blocks(
        self,
        prompt: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Create Slack block kit blocks for the feedback prompt.

        Args:
            prompt: Prompt configuration from create_resolution_prompt

        Returns:
            List of Slack block kit blocks
        """
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "Incident Feedback Request",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"The incident `{prompt['incident_id']}` has been resolved. "
                        "Please provide feedback on the AI analysis."
                    ),
                },
            },
            {"type": "divider"},
        ]

        for question in prompt["questions"]:
            # Question text
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*{question['question']}*",
                    },
                }
            )

            # Context if available
            if question.get("context"):
                blocks.append(
                    {
                        "type": "context",
                        "elements": [
                            {
                                "type": "mrkdwn",
                                "text": f"_AI suggestion: {question['context'][:200]}_",
                            }
                        ],
                    }
                )

            # Radio buttons for options
            blocks.append(
                {
                    "type": "actions",
                    "block_id": f"feedback_{question['id']}",
                    "elements": [
                        {
                            "type": "radio_buttons",
                            "action_id": f"rating_{question['id']}",
                            "options": [
                                {
                                    "text": {
                                        "type": "plain_text",
                                        "text": opt["label"],
                                    },
                                    "value": f"{prompt['id']}:{question['id']}:{opt['value']}",
                                }
                                for opt in question["options"]
                            ],
                        }
                    ],
                }
            )

        # Submit button
        blocks.append(
            {
                "type": "actions",
                "block_id": "submit_feedback",
                "elements": [
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Submit Feedback",
                        },
                        "style": "primary",
                        "action_id": "submit_feedback",
                        "value": prompt["id"],
                    },
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Skip",
                        },
                        "action_id": "skip_feedback",
                        "value": prompt["id"],
                    },
                ],
            }
        )

        return blocks

    def get_pending_prompt(self, prompt_id: str) -> dict[str, Any] | None:
        """Get a pending prompt by ID.

        Args:
            prompt_id: ID of the prompt

        Returns:
            Prompt configuration or None if not found/expired
        """
        prompt = self._pending_prompts.get(prompt_id)
        if not prompt:
            return None

        # Check expiration
        expires_at = datetime.fromisoformat(prompt["expires_at"])
        if datetime.now(timezone.utc) > expires_at:
            del self._pending_prompts[prompt_id]
            return None

        return prompt

    def mark_prompt_completed(self, prompt_id: str) -> None:
        """Mark a prompt as completed and remove from pending.

        Args:
            prompt_id: ID of the prompt to complete
        """
        if prompt_id in self._pending_prompts:
            del self._pending_prompts[prompt_id]

    def register_callback(
        self,
        prompt_id: str,
        callback: Callable[[ResolutionFeedback], Any],
    ) -> None:
        """Register a callback for when feedback is received.

        Args:
            prompt_id: ID of the prompt
            callback: Function to call with feedback
        """
        self._prompt_callbacks[prompt_id] = callback

    async def trigger_callback(
        self,
        prompt_id: str,
        feedback: ResolutionFeedback,
    ) -> None:
        """Trigger the callback for a prompt.

        Args:
            prompt_id: ID of the prompt
            feedback: Collected feedback
        """
        callback = self._prompt_callbacks.get(prompt_id)
        if callback:
            if asyncio.iscoroutinefunction(callback):
                await callback(feedback)
            else:
                callback(feedback)
            del self._prompt_callbacks[prompt_id]


class FeedbackCollector:
    """Collects and validates user feedback.

    Handles the process of gathering feedback from various sources
    (Slack, API, etc.) and creating validated ResolutionFeedback objects.
    """

    def __init__(
        self,
        config: LearningConfig,
        store: FeedbackStore | None = None,
    ) -> None:
        """Initialize feedback collector.

        Args:
            config: Learning system configuration
            store: Optional feedback storage backend
        """
        self.config = config
        self.store = store
        self._validators: list[Callable[[ResolutionFeedback], bool]] = []

    def add_validator(
        self,
        validator: Callable[[ResolutionFeedback], bool],
    ) -> None:
        """Add a feedback validator.

        Args:
            validator: Function that returns True if feedback is valid
        """
        self._validators.append(validator)

    async def collect_from_prompt_response(
        self,
        prompt_id: str,
        responses: dict[str, Any],
        provided_by: str = "anonymous",
    ) -> ResolutionFeedback | None:
        """Collect feedback from prompt responses.

        Args:
            prompt_id: ID of the prompt being responded to
            responses: Dictionary of question_id -> response
            provided_by: User or system providing feedback

        Returns:
            ResolutionFeedback object or None if invalid
        """
        # Parse responses into feedback object
        feedback = ResolutionFeedback(
            incident_id=responses.get("incident_id", ""),
            provided_by=provided_by,
        )

        # Map response values to feedback fields
        for question_id, response in responses.items():
            if question_id == "root_cause_accuracy":
                feedback.root_cause_rating = FeedbackRating(response.get("rating"))
                feedback.correct_root_cause = response.get("comment")
            elif question_id == "remediation_effectiveness":
                feedback.remediation_rating = FeedbackRating(response.get("rating"))
                feedback.correct_remediation = response.get("comment")
            elif question_id == "runbook_usefulness":
                feedback.runbook_rating = FeedbackRating(response.get("rating"))
            elif question_id == "comments":
                feedback.comments = response

        # Copy metadata from prompt
        if "ai_confidence" in responses:
            feedback.ai_confidence = responses["ai_confidence"]
        if "suggested_runbook" in responses:
            feedback.suggested_runbook = responses["suggested_runbook"]
        if "suggested_root_cause" in responses:
            feedback.suggested_root_cause = responses["suggested_root_cause"]

        # Validate
        if not self._validate_feedback(feedback):
            logger.warning(
                "Invalid feedback received",
                prompt_id=prompt_id,
                incident_id=feedback.incident_id,
            )
            return None

        # Store if we have a backend
        if self.store:
            await self.store.save_feedback(feedback)

        logger.info(
            "Feedback collected",
            feedback_id=feedback.id,
            incident_id=feedback.incident_id,
            root_cause_rating=feedback.root_cause_rating,
            remediation_rating=feedback.remediation_rating,
        )

        return feedback

    async def collect_direct_feedback(
        self,
        incident_id: str,
        root_cause_rating: FeedbackRating | None = None,
        remediation_rating: FeedbackRating | None = None,
        runbook_rating: FeedbackRating | None = None,
        comments: str | None = None,
        correct_root_cause: str | None = None,
        correct_remediation: str | None = None,
        provided_by: str = "anonymous",
        incident_resolved: bool = False,
        resolution_time_seconds: float | None = None,
        ai_confidence: float | None = None,
        suggested_runbook: str | None = None,
        suggested_root_cause: str | None = None,
    ) -> ResolutionFeedback | None:
        """Collect feedback directly via API.

        Args:
            incident_id: ID of the incident
            root_cause_rating: Rating for root cause accuracy
            remediation_rating: Rating for remediation effectiveness
            runbook_rating: Rating for runbook usefulness
            comments: Optional user comments
            correct_root_cause: User-provided correct root cause
            correct_remediation: User-provided correct remediation
            provided_by: User providing feedback
            incident_resolved: Whether incident was resolved
            resolution_time_seconds: Time to resolution
            ai_confidence: AI confidence at suggestion time
            suggested_runbook: Runbook that was suggested
            suggested_root_cause: Root cause that was suggested

        Returns:
            ResolutionFeedback object or None if invalid
        """
        feedback = ResolutionFeedback(
            incident_id=incident_id,
            root_cause_rating=root_cause_rating,
            remediation_rating=remediation_rating,
            runbook_rating=runbook_rating,
            comments=comments,
            correct_root_cause=correct_root_cause,
            correct_remediation=correct_remediation,
            provided_by=provided_by,
            incident_resolved=incident_resolved,
            resolution_time_seconds=resolution_time_seconds,
            ai_confidence=ai_confidence,
            suggested_runbook=suggested_runbook,
            suggested_root_cause=suggested_root_cause,
        )

        if not self._validate_feedback(feedback):
            logger.warning(
                "Invalid direct feedback",
                incident_id=incident_id,
            )
            return None

        if self.store:
            await self.store.save_feedback(feedback)

        logger.info(
            "Direct feedback collected",
            feedback_id=feedback.id,
            incident_id=incident_id,
        )

        return feedback

    def _validate_feedback(self, feedback: ResolutionFeedback) -> bool:
        """Validate feedback using registered validators.

        Args:
            feedback: Feedback to validate

        Returns:
            True if feedback is valid
        """
        # Must have incident ID
        if not feedback.incident_id:
            return False

        # Must have at least one rating
        if (
            feedback.root_cause_rating is None
            and feedback.remediation_rating is None
            and feedback.runbook_rating is None
        ):
            return False

        # Run custom validators
        for validator in self._validators:
            if not validator(feedback):
                return False

        return True


class FeedbackManager:
    """High-level manager for the feedback system.

    Coordinates between prompt generation, collection, and processing
    of feedback to improve the learning system.
    """

    def __init__(
        self,
        config: LearningConfig,
        store: FeedbackStore | None = None,
    ) -> None:
        """Initialize feedback manager.

        Args:
            config: Learning system configuration
            store: Optional feedback storage backend
        """
        self.config = config
        self.store = store
        self.prompt_generator = FeedbackPrompt(config)
        self.collector = FeedbackCollector(config, store)
        self._feedback_handlers: list[Callable[[ResolutionFeedback], Any]] = []

    def register_feedback_handler(
        self,
        handler: Callable[[ResolutionFeedback], Any],
    ) -> None:
        """Register a handler to be called when feedback is received.

        Args:
            handler: Function to call with new feedback
        """
        self._feedback_handlers.append(handler)

    async def request_feedback(
        self,
        incident_id: str,
        suggested_root_cause: str | None = None,
        suggested_runbook: str | None = None,
        ai_confidence: float | None = None,
        notification_channel: str | None = None,
    ) -> dict[str, Any]:
        """Request feedback for a resolved incident.

        Args:
            incident_id: ID of the resolved incident
            suggested_root_cause: AI's suggested root cause
            suggested_runbook: AI's suggested runbook
            ai_confidence: AI's confidence score
            notification_channel: Optional channel to send prompt to

        Returns:
            Prompt configuration
        """
        if not self.config.enabled or not self.config.prompt_after_resolution:
            logger.debug(
                "Feedback prompts disabled",
                incident_id=incident_id,
            )
            return {}

        prompt = self.prompt_generator.create_resolution_prompt(
            incident_id=incident_id,
            suggested_root_cause=suggested_root_cause,
            suggested_runbook=suggested_runbook,
            ai_confidence=ai_confidence,
        )

        logger.info(
            "Feedback prompt created",
            prompt_id=prompt["id"],
            incident_id=incident_id,
        )

        return prompt

    async def process_feedback_response(
        self,
        prompt_id: str,
        responses: dict[str, Any],
        provided_by: str = "anonymous",
    ) -> ResolutionFeedback | None:
        """Process a feedback response.

        Args:
            prompt_id: ID of the prompt being responded to
            responses: Response data
            provided_by: User providing feedback

        Returns:
            Processed feedback or None
        """
        # Get the original prompt
        prompt = self.prompt_generator.get_pending_prompt(prompt_id)
        if not prompt:
            logger.warning(
                "Prompt not found or expired",
                prompt_id=prompt_id,
            )
            return None

        # Add metadata from prompt to responses
        responses["incident_id"] = prompt["incident_id"]
        responses["ai_confidence"] = prompt["metadata"].get("ai_confidence")
        responses["suggested_runbook"] = prompt["metadata"].get("suggested_runbook")
        responses["suggested_root_cause"] = prompt["metadata"].get("suggested_root_cause")

        # Collect the feedback
        feedback = await self.collector.collect_from_prompt_response(
            prompt_id=prompt_id,
            responses=responses,
            provided_by=provided_by,
        )

        if feedback:
            # Mark prompt as completed
            self.prompt_generator.mark_prompt_completed(prompt_id)

            # Trigger prompt callback
            await self.prompt_generator.trigger_callback(prompt_id, feedback)

            # Call registered handlers
            await self._notify_handlers(feedback)

        return feedback

    async def submit_direct_feedback(
        self,
        incident_id: str,
        root_cause_rating: FeedbackRating | None = None,
        remediation_rating: FeedbackRating | None = None,
        runbook_rating: FeedbackRating | None = None,
        comments: str | None = None,
        correct_root_cause: str | None = None,
        correct_remediation: str | None = None,
        provided_by: str = "anonymous",
        incident_resolved: bool = False,
        resolution_time_seconds: float | None = None,
        ai_confidence: float | None = None,
        suggested_runbook: str | None = None,
        suggested_root_cause: str | None = None,
    ) -> ResolutionFeedback | None:
        """Submit feedback directly without a prompt.

        Args:
            incident_id: ID of the incident
            root_cause_rating: Rating for root cause accuracy
            remediation_rating: Rating for remediation effectiveness
            runbook_rating: Rating for runbook usefulness
            comments: Optional user comments
            correct_root_cause: User-provided correct root cause
            correct_remediation: User-provided correct remediation
            provided_by: User providing feedback
            incident_resolved: Whether incident was resolved
            resolution_time_seconds: Time to resolution
            ai_confidence: AI confidence at suggestion time
            suggested_runbook: Runbook that was suggested
            suggested_root_cause: Root cause that was suggested

        Returns:
            ResolutionFeedback object or None if invalid
        """
        feedback = await self.collector.collect_direct_feedback(
            incident_id=incident_id,
            root_cause_rating=root_cause_rating,
            remediation_rating=remediation_rating,
            runbook_rating=runbook_rating,
            comments=comments,
            correct_root_cause=correct_root_cause,
            correct_remediation=correct_remediation,
            provided_by=provided_by,
            incident_resolved=incident_resolved,
            resolution_time_seconds=resolution_time_seconds,
            ai_confidence=ai_confidence,
            suggested_runbook=suggested_runbook,
            suggested_root_cause=suggested_root_cause,
        )

        if feedback:
            await self._notify_handlers(feedback)

        return feedback

    async def get_feedback_summary(
        self,
        incident_id: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> dict[str, Any]:
        """Get a summary of feedback.

        Args:
            incident_id: Optional incident ID to filter by
            start_date: Optional start date
            end_date: Optional end date

        Returns:
            Dictionary with feedback summary statistics
        """
        if not self.store:
            return {"error": "No feedback store configured"}

        feedback_list: list[ResolutionFeedback] = []

        if incident_id:
            feedback_list = await self.store.get_feedback_for_incident(incident_id)
        elif start_date and end_date:
            feedback_list = await self.store.get_feedback_in_range(
                start=start_date,
                end=end_date,
            )

        if not feedback_list:
            return {
                "total_feedback": 0,
                "root_cause_ratings": {},
                "remediation_ratings": {},
                "runbook_ratings": {},
            }

        # Calculate statistics
        root_cause_ratings: dict[str, int] = {}
        remediation_ratings: dict[str, int] = {}
        runbook_ratings: dict[str, int] = {}
        total_weight = 0.0

        for fb in feedback_list:
            weight = fb.calculate_weight()
            total_weight += weight

            if fb.root_cause_rating:
                rating = fb.root_cause_rating.value
                root_cause_ratings[rating] = root_cause_ratings.get(rating, 0) + 1

            if fb.remediation_rating:
                rating = fb.remediation_rating.value
                remediation_ratings[rating] = remediation_ratings.get(rating, 0) + 1

            if fb.runbook_rating:
                rating = fb.runbook_rating.value
                runbook_ratings[rating] = runbook_ratings.get(rating, 0) + 1

        # Calculate accuracy scores
        root_cause_accuracy = self._calculate_accuracy(root_cause_ratings)
        remediation_accuracy = self._calculate_accuracy(remediation_ratings)
        runbook_accuracy = self._calculate_accuracy(runbook_ratings)

        return {
            "total_feedback": len(feedback_list),
            "average_weight": total_weight / len(feedback_list) if feedback_list else 0,
            "root_cause_ratings": root_cause_ratings,
            "root_cause_accuracy": root_cause_accuracy,
            "remediation_ratings": remediation_ratings,
            "remediation_accuracy": remediation_accuracy,
            "runbook_ratings": runbook_ratings,
            "runbook_accuracy": runbook_accuracy,
        }

    def _calculate_accuracy(self, ratings: dict[str, int]) -> float:
        """Calculate accuracy score from rating distribution.

        Args:
            ratings: Dictionary of rating -> count

        Returns:
            Accuracy score between 0 and 1
        """
        if not ratings:
            return 0.0

        total = sum(ratings.values())
        if total == 0:
            return 0.0

        # Weight: correct=1.0, partially_correct=0.5, incorrect=0.0
        weighted_sum = (
            ratings.get(FeedbackRating.CORRECT.value, 0) * 1.0 +
            ratings.get(FeedbackRating.PARTIALLY_CORRECT.value, 0) * 0.5 +
            ratings.get(FeedbackRating.INCORRECT.value, 0) * 0.0
        )

        return weighted_sum / total

    async def _notify_handlers(self, feedback: ResolutionFeedback) -> None:
        """Notify all registered handlers of new feedback.

        Args:
            feedback: The new feedback
        """
        for handler in self._feedback_handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(feedback)
                else:
                    handler(feedback)
            except Exception as e:
                logger.error(
                    "Feedback handler error",
                    error=str(e),
                    feedback_id=feedback.id,
                )
