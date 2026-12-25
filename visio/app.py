"""Streamlit entry point for the Visio public demo.

Run with::

    streamlit run visio/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# ``streamlit run`` executes this file as a plain script, outside the ``visio``
# package: relative imports fail and the repository root is not importable.
ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from visio.auth import current_user
from visio.pages import tenant_template
from visio.synthetic import TENANT_PROFILES


def main() -> None:
    st.set_page_config(page_title="Proportione Visio (public demo)", layout="wide", page_icon="📊")

    user = current_user()
    st.sidebar.title("Proportione Visio")
    st.sidebar.caption("Public demo · synthetic data")
    st.sidebar.write(f"Signed in as **{user.display_name}**")
    st.sidebar.caption(f"{user.email}")

    options = [(tid, TENANT_PROFILES[tid].display_name) for tid in user.allowed_tenants if tid in TENANT_PROFILES]
    if not options:
        st.error("This user has no tenants configured.")
        return

    labels = [name for _, name in options]
    choice = st.sidebar.radio("Tenant", labels, index=0)
    tenant_id = options[labels.index(choice)][0]
    days = st.sidebar.slider("Window (days)", min_value=14, max_value=180, value=90, step=14)

    tenant_template.render(tenant_id=tenant_id, days=days)

    with st.sidebar.expander("About this demo"):
        st.markdown(
            "All data is synthetic. See `ARQUITECTURA.md` for the contract that "
            "production satisfies and the swap path to self-hosted components."
        )


if __name__ == "__main__":
    # Explicit navigation: otherwise Streamlit lists every file in ``visio/pages/``
    # as a page of its own, and the template cannot run on its own.
    st.navigation([st.Page(main, title="Proportione Visio")], position="hidden").run()
