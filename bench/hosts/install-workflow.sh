# Install the isolated Browser Use workflow controller from its immutable upstream lock.
set -eu
cd "$(dirname "$0")"
rev=8b72e5e328a9b752212261434dcb065db7ca80ec
if [ ! -e .workflow-use ]; then
  git clone --no-checkout https://github.com/browser-use/workflow-use.git .workflow-use
  git -C .workflow-use checkout --detach "$rev"
fi
test "$(git -C .workflow-use rev-parse HEAD)" = "$rev"
cd .workflow-use/workflows
uv sync --python 3.12 --frozen --no-dev
uv pip install --python .venv/bin/python playwright==1.66.0
PYTHON_DOTENV_DISABLED=1 ANONYMIZED_TELEMETRY=false .venv/bin/python -c 'from workflow_use import WorkflowDefinitionSchema; from workflow_use.controller.service import WorkflowController'
