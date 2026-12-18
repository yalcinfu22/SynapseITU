"""The local-only CV summary generator of the running application, from the environment.

The CV text goes only to the local model server that ``LocalCvChatBackend`` allows
(``LOCAL_CV_BASE_URL``, no key). So these settings are apart from ``LLM_*``, which can name a
hosted provider for the other features:

- ``CV_SUMMARY_MODEL``: the model on the local server. Empty or not set: no generator, and an
  uploaded CV keeps a pending summary.
- ``CV_SUMMARY_TIMEOUT_SECONDS``: the limit of one summary (default 60).
"""

import os
from collections.abc import Mapping

from app.ai.config import AISettings
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.cv_summary.service import CvSummaryService, build_local_cv_summary_service


def local_cv_summary_from_env(env: Mapping[str, str] | None = None) -> CvSummaryService | None:
    env = os.environ if env is None else env
    model = env.get("CV_SUMMARY_MODEL", "").strip()
    if not model:
        return None
    settings = AISettings(
        llm_base_url=LOCAL_CV_BASE_URL,
        llm_model=model,
        llm_api_key="",
        llm_timeout_s=float(env.get("CV_SUMMARY_TIMEOUT_SECONDS", 60)),
    )
    return build_local_cv_summary_service(settings)
