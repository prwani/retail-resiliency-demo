import unittest
from retail.storage import Problem
from retail.support import Support, TOOLS


class SupportContractTests(unittest.TestCase):
    def definition(self):
        return {"kind": "prompt", "harness": {"type": "microsoft_copilot_preview"}, "tools": [
            {"type": "microsoft_copilot_toolset_preview", "default_config": {"enabled": False}}, *TOOLS]}

    def test_disabled_harness_and_exact_read_only_tools(self):
        Support.validate_definition(self.definition())

    def test_default_enabled_or_extra_tools_fail_closed(self):
        for change in ["enabled", "extra", "hosted"]:
            definition = self.definition()
            if change == "enabled":
                definition["tools"][0]["default_config"]["enabled"] = True
            elif change == "extra":
                definition["tools"].append({"type": "web_search"})
            else:
                definition["kind"] = "hosted"
            with self.assertRaises(Problem):
                Support.validate_definition(definition)

    def test_installed_sdk_serialization_matches_safety_validator(self):
        from azure.ai.projects.models import (PromptAgentDefinition, MicrosoftCopilotToolsetPreview,
                                               MicrosoftCopilotToolsetDefaultConfig)
        definition = self.definition()
        tools = [MicrosoftCopilotToolsetPreview(default_config=MicrosoftCopilotToolsetDefaultConfig(enabled=False)),
                 *TOOLS]
        model = PromptAgentDefinition(model="candidate", instructions="Synthetic demo only.",
            harness=definition["harness"], tools=tools)
        Support.validate_definition(model.as_dict())

    def test_customer_identity_cannot_be_injected_into_tools(self):
        support = Support(None)
        for name, args in [("get_my_profile_summary", {"customer_id": "other"}),
                           ("get_my_order_status", {"order_id": "ORD-" + "A" * 16, "customer_id": "other"}),
                           ("refund_order", {})]:
            with self.assertRaises(Problem):
                support.tool(name, args, "real-customer", "trace")


if __name__ == "__main__":
    unittest.main()
