from jit_ui.domain.models import ActionSpec, ElementFingerprint, Observation, TaskRequest
import pytest
from jit_ui.exploration import ExplorationError, validate_proposal
from jit_ui.providers.action_catalog import build_catalog


def test_executor_requires_explicit_model_fill_and_never_rewrites_click():
    task = TaskRequest(site_id="web", task="Enter name Ada", parameters={"name": "Ada"})
    observation = Observation(url="https://example.com/", elements=[ElementFingerprint(index=2, tag="input", role="textbox", name="Name")])
    with pytest.raises(ExplorationError):
        validate_proposal(ActionSpec(action="click", target_index=2, value="Ada"), observation, task, {"start_url": observation.url})
    action = validate_proposal(ActionSpec(action="fill", target_index=2, value="Ada"), observation, task,
                               {"start_url": observation.url})
    assert action.action == "fill" and action.value_ref == "name"


def test_general_date_picker_can_be_opened_by_click():
    task = TaskRequest(site_id="web", task="Choose departure date")
    observation = Observation(url="https://example.com/", elements=[ElementFingerprint(index=3, tag="input", role="textbox", name="Departure")])
    assert validate_proposal(ActionSpec(action="click", target_index=3), observation, task,
                             {"start_url": observation.url}).action == "click"


def test_fixture_credentials_bind_to_their_login_fields_only():
    task = TaskRequest(site_id="admin", goal_id="ship_order", task="Find order 1042", parameters={"order_id": "1042"})
    observation = Observation(url="http://local/admin", elements=[
        ElementFingerprint(index=1, tag="input", role="textbox", name="Username", input_type="text"),
        ElementFingerprint(index=2, tag="input", name="Password", input_type="password"),
        ElementFingerprint(index=3, tag="input", role="searchbox", name="Search order ID", input_type="search"),
    ])
    site = {"credentials": {"username": "fixture-user", "password": "fixture-password"}}
    bindings = {(candidate["target"], candidate["parameter"])
                for candidate in build_catalog(observation, task) if candidate["op"] == "fill" and "parameter" in candidate}
    assert bindings == {(1, "username"), (2, "password"), (3, "order_id")}
    for index, reference in bindings:
        action = ActionSpec(action="fill", target_index=index, value_ref=reference)
        assert validate_proposal(action, observation, task, site).value_ref == reference
    with pytest.raises(ExplorationError, match="incompatible"):
        validate_proposal(ActionSpec(action="fill", target_index=3, value_ref="password"), observation, task, site)
