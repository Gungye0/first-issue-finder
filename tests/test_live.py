import json

import pytest
from typer.testing import CliRunner

from first_issue_finder.cli import app


@pytest.mark.live
def test_airflow_live():
    result = CliRunner().invoke(app, ["find", "apache/airflow", "--json", "--limit", "3"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert isinstance(data, list)
    assert all(d["url"].startswith("https://github.com/apache/airflow/issues/") for d in data)
