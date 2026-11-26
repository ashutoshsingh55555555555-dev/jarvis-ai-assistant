"""Plan executor running steps under security policies, validation, and emergency stop."""

from __future__ import annotations
from typing import Dict, Any, Optional, Callable
from core.planner import ExecutionPlan, PlanStep, StepStatus
from tools.tool_registry import get_tool_registry
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class PlanExecutor:
    """Executes validated plan steps deterministically and stops immediately upon failure or emergency stop."""

    def __init__(self, step_callback: Optional[Callable[[PlanStep], None]] = None):
        self.registry = get_tool_registry()
        self.emergency_stop = get_emergency_stop()
        self._audit = get_audit_logger()
        self.step_callback = step_callback

    def execute_plan(self, plan: ExecutionPlan, auto_confirmed: bool = False) -> ExecutionPlan:
        """Executes all steps in a plan in order."""
        self._audit.info(f"Beginning execution of plan {plan.plan_id} ({len(plan.steps)} steps)")

        for idx, step in enumerate(plan.steps):
            plan.current_step_index = idx

            # 1. Emergency Stop Check
            if self.emergency_stop.is_triggered():
                step.status = StepStatus.FAILED
                step.error = f"Aborted: Emergency Stop is active ({self.emergency_stop.get_reason()})"
                plan.has_failed = True
                self._audit.warning(f"Plan {plan.plan_id} halted by Emergency Stop at step {step.step_id}")
                break

            step.status = StepStatus.RUNNING
            if self.step_callback:
                self.step_callback(step)

            # 2. Tool Execution via ToolRegistry (handles validation, permission check, audit log)
            tool_res = self.registry.execute_tool(
                tool_name=step.tool_name,
                arguments=step.arguments,
                auto_confirmed=auto_confirmed
            )

            # 3. Validate Step Result
            if tool_res.success:
                step.status = StepStatus.COMPLETED
                step.result = tool_res.data
                step.metadata = tool_res.metadata or {}
                if self.step_callback:
                    self.step_callback(step)
            else:
                step.status = StepStatus.FAILED
                step.error = tool_res.error
                plan.has_failed = True
                if self.step_callback:
                    self.step_callback(step)

                # CRITICAL RULE: Never continue blindly after a failed step
                self._audit.warning(
                    f"Step {step.step_id} failed: {step.error}. Halting remaining plan execution."
                )
                # Mark remaining steps as SKIPPED
                for remaining_step in plan.steps[idx + 1:]:
                    remaining_step.status = StepStatus.SKIPPED
                break

        plan.is_completed = not plan.has_failed
        return plan
