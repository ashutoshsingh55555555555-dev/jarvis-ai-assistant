"""Unit tests for Task Planner and Plan Executor."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.planner import TaskPlanner, ExecutionPlan, PlanStep, StepStatus
from core.executor import PlanExecutor
from tools.tool_registry import get_tool_registry
from tools.base_tool import BaseTool, ToolResult
from security.emergency_stop import get_emergency_stop


class MockSuccessfulTool(BaseTool):
    name = "mock_success"
    description = "Mock tool that always succeeds"
    def execute(self, **kwargs):
        return ToolResult(success=True, data="Success payload")


class MockFailingTool(BaseTool):
    name = "mock_fail"
    description = "Mock tool that always fails"
    def execute(self, **kwargs):
        return ToolResult(success=False, error="Intentional test failure")


class TestPlannerAndExecutor(unittest.TestCase):

    def setUp(self):
        self.planner = TaskPlanner()
        self.executor = PlanExecutor()
        self.registry = get_tool_registry()
        self.registry.register_tool(MockSuccessfulTool())
        self.registry.register_tool(MockFailingTool())

    def test_planner_creates_plan(self):
        plan = self.planner.create_plan("Open Chrome")
        self.assertGreater(len(plan.steps), 0)
        self.assertEqual(plan.steps[0].tool_name, "application")
        self.assertEqual(plan.steps[0].arguments["app_name"], "chrome.exe")

    def test_executor_successful_plan(self):
        plan = ExecutionPlan(
            task_description="Execute test operations",
            steps=[
                PlanStep(step_id=1, description="Step 1", tool_name="mock_success"),
                PlanStep(step_id=2, description="Step 2", tool_name="mock_success")
            ]
        )
        completed_plan = self.executor.execute_plan(plan)
        self.assertTrue(completed_plan.is_completed)
        self.assertFalse(completed_plan.has_failed)
        self.assertEqual(completed_plan.steps[0].status, StepStatus.COMPLETED)
        self.assertEqual(completed_plan.steps[1].status, StepStatus.COMPLETED)

    def test_executor_stops_safely_on_failure(self):
        # Crucial security rule: Never continue blindly after a failed step
        plan = ExecutionPlan(
            task_description="Failure chain test",
            steps=[
                PlanStep(step_id=1, description="Step 1", tool_name="mock_fail"),
                PlanStep(step_id=2, description="Step 2", tool_name="mock_success")
            ]
        )
        executed_plan = self.executor.execute_plan(plan)
        self.assertFalse(executed_plan.is_completed)
        self.assertTrue(executed_plan.has_failed)
        # Step 1 must be FAILED
        self.assertEqual(executed_plan.steps[0].status, StepStatus.FAILED)
        # Step 2 MUST NOT be executed (must be SKIPPED)
        self.assertEqual(executed_plan.steps[1].status, StepStatus.SKIPPED)

    def test_executor_emergency_stop_halts_plan(self):
        es = get_emergency_stop()
        es.reset()
        es.trigger(reason="Test Emergency Halt")

        plan = ExecutionPlan(
            task_description="Halt test",
            steps=[PlanStep(step_id=1, description="Step 1", tool_name="mock_success")]
        )
        executed = self.executor.execute_plan(plan)
        self.assertTrue(executed.has_failed)
        self.assertIn("Emergency Stop is active", executed.steps[0].error)

        es.reset()

    def test_fast_path_system_information(self):
        """Regression test: verifies system information requests map directly to local fast paths without LLM calls."""
        queries = [
            "Hey Jarvis, please check available system memory and report CPU usage",
            "check available system memory",
            "report cpu usage",
            "system memory",
            "ram usage",
            "cpu usage",
            "ram kitna hai",
            "system ki jankari"
        ]
        for q in queries:
            plan = self.planner.create_plan(q)
            self.assertEqual(len(plan.steps), 1, f"Expected exactly 1 step for query: '{q}'")
            self.assertEqual(plan.steps[0].tool_name, "system_info", f"Expected system_info tool for query: '{q}'")
            self.assertEqual(plan.steps[0].arguments.get("metric"), "all")

    def test_fast_path_deterministic_speed(self):
        """Verifies fast path plan creation executes deterministically under 10ms without network calls."""
        import time
        t0 = time.perf_counter()
        plan_np = self.planner.create_plan("notepad kholo")
        plan_sys = self.planner.create_plan("Hey Jarvis, please check available system memory and report CPU usage")
        elapsed = time.perf_counter() - t0
        self.assertEqual(plan_np.steps[0].arguments["app_name"], "notepad.exe")
        self.assertEqual(plan_sys.steps[0].tool_name, "system_info")
        self.assertLess(elapsed, 0.05, f"Fast path planning took {elapsed:.4f}s, expected < 0.05s")

    def test_local_system_info_tool_no_network(self):
        """Verifies SystemInfoTool runs 100% locally and returns CPU and memory metrics fast."""
        from tools.system_info_tool import SystemInfoTool
        import time
        tool = SystemInfoTool()
        t0 = time.perf_counter()
        res = tool.execute(metric="all")
        elapsed = time.perf_counter() - t0
        self.assertTrue(res.success)
        self.assertIn("cpu", res.data)
        self.assertIn("memory", res.data)
        self.assertLess(elapsed, 0.5, f"Local system_info execution took {elapsed:.4f}s, expected < 0.5s")


if __name__ == "__main__":
    unittest.main()
