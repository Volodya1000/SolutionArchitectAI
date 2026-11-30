from solution_architect_ai.presentation.api import create_http_app


def test_task_creation_has_a_server_scoped_http_contract() -> None:
    paths: dict[str, object] = create_http_app().openapi()["paths"]
    assert "/api/projects/{project_id}/tasks" in paths
