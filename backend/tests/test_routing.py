import pytest

from jit_ui.config import Settings
from jit_ui.domain.models import ParameterSpec, TaskRequest, WorkflowIR
from jit_ui.routing import validate_parameters
from jit_ui.routing.signatures import abstract_intent
from jit_ui.runtime.service import RuntimeService


def workflow(**changes):
    values = {"workflow_id": "active", "site_id": "amazon_in", "goal_id": "search_products",
              "intent_signature": "search", "parameters": {"query": ParameterSpec()}, "steps": []}
    values.update(changes)
    return WorkflowIR(**values)


def search_request(**changes):
    values = {"site_id": "amazon_in", "goal_id": "search_products", "task": "Find backpacks", "parameters": {"query": "backpacks"}}
    values.update(changes)
    return TaskRequest(**values)


async def test_similar_workflow_lookup_filters_by_scope_and_checks_the_active_version(tmp_path):
    runtime = RuntimeService(Settings(_env_file=None, data_dir=tmp_path))
    task = TaskRequest(site_id="shop", goal_id="search_products", provider="fixture", mode="hot",
                       task="Find shoes under 5000 sorted by rating",
                       parameters={"product_name": "shoes", "max_price": 5000})
    saved = workflow(site_id="shop", intent_signature="search_products: search <product_name> under <max_price> sorted by rating",
                     parameters={"product_name": ParameterSpec(), "max_price": ParameterSpec(type="integer")},
                     metadata={"simulated": True})
    try:
        runtime.repository.publish(saved, "# learned")
        runtime.repository.publish(saved.model_copy(update={"workflow_id": "other-shop", "metadata": {},
                                                              "intent_signature": abstract_intent(task)}), "# other provider")
        assert (await runtime.route(task)).workflow_id == saved.workflow_id
        assert await runtime.route(task.model_copy(update={"mode": "cold"})) is None

        updated = saved.model_copy(update={"version": 2, "parent_version": 1, "intent_signature": "unrelated task"})
        runtime.repository.publish(updated, "# changed", expected_version=1)
        assert await runtime.route(task) is None
        await runtime.activate(saved.workflow_id, 1)
        assert (await runtime.route(task)).version == 1
    finally:
        runtime.repository.close()


@pytest.mark.parametrize("changes", [
    {"site_id": "shop"}, {"goal_id": "purchase"}, {"runtime_version": 2}, {"schema_version": 2},
    {"parameters": {"order_id": ParameterSpec(type="integer")}},
])
async def test_router_rejects_incompatible_authoritative_ir(tmp_path, changes):
    runtime = RuntimeService(Settings(_env_file=None, data_dir=tmp_path))
    try:
        runtime.repository.publish(workflow(**changes), "# incompatible")
        assert await runtime.route(search_request()) is None
    finally:
        runtime.repository.close()


def test_abstract_intent_removes_parameter_literals():
    assert abstract_intent(search_request()) == "search_products: find <query>"


@pytest.mark.parametrize("parameters", [{}, {"query": ""}, {"query": 123}, {"query": "x", "extra": 1}])
def test_strict_parameter_validation(parameters):
    with pytest.raises(ValueError):
        validate_parameters(parameters, {"query": ParameterSpec()})


def test_numeric_parameters_reject_booleans_and_nonfinite_values():
    with pytest.raises(ValueError):
        validate_parameters({"price": True}, {"price": ParameterSpec(type="integer")})
    with pytest.raises(ValueError):
        validate_parameters({"price": float("inf")}, {"price": ParameterSpec(type="number")})
