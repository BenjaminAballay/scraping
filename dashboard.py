"""Streamlit Dashboard for Email Scraping & Validation API."""

import streamlit as st
import pandas as pd
import requests
import plotly.express as px
import time
from typing import List, Optional, Dict, Any

DEFAULT_API_URL = "http://localhost:8000"


def check_api_health(api_url: str, api_key: str) -> Dict[str, Any]:
    """Check API health and return detailed status."""
    try:
        response = requests.get(
            f"{api_url}/health",
            headers={"X-API-Key": api_key},
            timeout=5
        )
        if response.status_code == 200:
            data = response.json()
            return {"connected": True, "data": data, "error": None}
        return {"connected": False, "data": None, "error": f"HTTP {response.status_code}"}
    except requests.exceptions.ConnectionError:
        return {"connected": False, "data": None, "error": "Connection refused"}
    except requests.exceptions.Timeout:
        return {"connected": False, "data": None, "error": "Timeout"}
    except Exception as e:
        return {"connected": False, "data": None, "error": str(e)}


def start_extraction(urls: List[str], run_smtp_check: bool, api_key: str, api_url: str) -> Optional[List[str]]:
    """Start the extraction process and return list of task_ids."""
    try:
        response = requests.post(
            f"{api_url}/api/v1/extract",
            json={"urls": urls, "run_smtp_check": run_smtp_check},
            headers={"X-API-Key": api_key},
            timeout=30
        )

        if response.status_code == 200:
            data = response.json()
            if data:
                return [item.get("task_id") for item in data if item.get("task_id")]
        return None
    except Exception as e:
        st.error(f"Error starting extraction: {str(e)}")
        return None


def get_task_results(task_id: str, api_key: str, api_url: str) -> Optional[Dict[str, Any]]:
    """Get task results and status."""
    try:
        response = requests.get(
            f"{api_url}/api/v1/results/{task_id}",
            headers={"X-API-Key": api_key},
            timeout=10
        )

        if response.status_code == 200:
            return response.json()
        return None
    except Exception:
        return None


def get_all_emails(api_key: str, api_url: str) -> Optional[pd.DataFrame]:
    """Fetch all emails from the API with pagination."""
    all_emails = []
    page = 1
    page_size = 100

    try:
        while True:
            response = requests.get(
                f"{api_url}/api/v1/emails",
                params={"page": page, "page_size": page_size},
                headers={"X-API-Key": api_key},
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()
                emails = data.get("emails", [])
                if not emails:
                    break
                all_emails.extend(emails)
                if page >= data.get("pages", 1):
                    break
                page += 1
            else:
                break

        if all_emails:
            return pd.DataFrame(all_emails)
        return None
    except Exception as e:
        st.error(f"Error fetching emails: {e}")
        return None


def create_domain_chart(df: pd.DataFrame) -> Optional[px.bar]:
    """Create a bar chart for top 5 domains."""
    if df is None or df.empty:
        return None

    domain_counts = df["domain"].value_counts().head(5).reset_index()
    domain_counts.columns = ["Domain", "Count"]

    fig = px.bar(
        domain_counts,
        x="Domain",
        y="Count",
        title="Top 5 Most Common Email Domains",
        color="Count",
        color_continuous_scale="Viridis",
        text="Count"
    )

    fig.update_layout(
        xaxis_title="Domain",
        yaxis_title="Email Count",
        showlegend=False
    )

    fig.update_traces(textposition="outside")

    return fig


def create_download_csv(df: pd.DataFrame) -> bytes:
    """Create CSV download content."""
    return df.to_csv(index=False).encode("utf-8")


def main():
    st.set_page_config(
        page_title="Email Scraper Dashboard",
        page_icon="📧",
        layout="wide",
        initial_sidebar_state="expanded"
    )

    st.title("📧 Email Scraper & Validator")
    st.markdown("---")

    with st.sidebar:
        st.header("🔐 Configuration")

        api_url = st.text_input(
            "API URL",
            value=DEFAULT_API_URL,
            help="Backend API URL",
            placeholder="http://localhost:8000"
        )

        api_key = st.text_input(
            "API Key",
            type="password",
            help="Enter your API key from the backend",
            placeholder="dev-api-key-12345"
        )

        run_smtp_check = st.toggle(
            "Enable SMTP Validation",
            value=False,
            help="Verify emails via SMTP handshake (slower but more accurate)"
        )

        st.markdown("---")

        # Connection status
        if api_key:
            health = check_api_health(api_url, api_key)
            if health["connected"]:
                st.success("✅ API Connected")
                st.json(health["data"])
            else:
                st.error(f"❌ API Unreachable: {health['error']}")
                st.info("Make sure: docker compose up is running")
        else:
            st.warning("⚠️ Enter API Key to connect")

    col1, col2 = st.columns([2, 1])

    with col1:
        st.subheader("🌐 Target URLs")

        url_input = st.text_area(
            "Enter URLs (one per line)",
            height=200,
            placeholder="https://example.com\nhttps://another-site.com/contact"
        )

    with col2:
        st.subheader("📊 Quick Stats")

        if api_key:
            df = get_all_emails(api_key, api_url)
            st.write(f"Debug: Found {len(df) if df is not None else 0} emails")
            if df is not None and not df.empty:
                total_emails = len(df)
                total_domains = df["domain"].nunique()
                smtp_verified = int(df["smtp_verified"].sum()) if "smtp_verified" in df.columns else 0

                st.metric("Total Emails", total_emails)
                st.metric("Unique Domains", total_domains)
                st.metric("SMTP Verified", smtp_verified)
            else:
                st.info("No emails extracted yet")
        else:
            st.info("Enter API Key to view stats")

    st.markdown("---")

    if st.button("🚀 Start Extraction", type="primary", use_container_width=True):
        if not api_key:
            st.error("Please enter an API key in the sidebar")
            return

        if not url_input.strip():
            st.error("Please enter at least one URL")
            return

        urls = [url.strip() for url in url_input.strip().split("\n") if url.strip()]

        if not urls:
            st.error("No valid URLs provided")
            return

        with st.spinner("Starting extraction..."):
            task_ids = start_extraction(urls, run_smtp_check, api_key, api_url)

        if not task_ids:
            st.error("Failed to start extraction. Check your API key and backend.")
            return

        st.success(f"✅ Extraction started! {len(task_ids)} task(s) created")
        st.info("⏳ Waiting for all tasks to complete...")

        progress_bar = st.progress(0)
        status_text = st.empty()

        max_wait_time = 300
        start_time = time.time()

        task_status = {}

        while True:
            all_completed = True
            all_failed = False
            completed_count = 0
            failed_count = 0

            for task_id in task_ids:
                results = get_task_results(task_id, api_key, api_url)

                if results is None:
                    all_completed = False
                    task_status[task_id] = "checking..."
                    continue

                status = results.get("status", "unknown")
                task_status[task_id] = status

                if status == "completed":
                    completed_count += 1
                elif status == "failed":
                    failed_count += 1
                    all_failed = True
                else:
                    all_completed = False

            if all_failed:
                progress_bar.progress(100)
                status_text.text("❌ Some tasks failed")
                for tid, stat in task_status.items():
                    if stat == "failed":
                        st.warning(f"Task {tid[:8]}... failed")
                break

            if all_completed:
                progress_bar.progress(100)
                break

            elapsed = time.time() - start_time
            if elapsed > max_wait_time:
                status_text.text("⏱️ Time exceeded, showing current status")
                progress_bar.progress(100)
                for tid, stat in task_status.items():
                    st.info(f"Task {tid[:12]}...: {stat}")
                break

            progress = min(0.9, ((completed_count + failed_count) / len(task_ids)))
            progress_bar.progress(progress)
            status_text.text(f"Processing: {completed_count} completed, {failed_count} failed, {len(task_ids) - completed_count - failed_count} pending")

            time.sleep(2)

        st.success("✅ All extractions completed!")

        total_found = 0
        total_valid = 0
        for task_id in task_ids:
            results = get_task_results(task_id, api_key, api_url)
            if results:
                total_found += results.get("total_found", 0)
                total_valid += results.get("total_valid", 0)

        st.markdown("### 📈 Results")

        m1, m2, m3 = st.columns(3)
        m1.metric("URLs Processed", len(urls))
        m2.metric("Emails Found", total_found)
        m3.metric("Valid Emails", total_valid)

        st.info("⏳ Fetching emails from database...")
        time.sleep(5)

        # Retry fetching up to 3 times if empty
        all_emails_df = None
        for attempt in range(3):
            all_emails_df = get_all_emails(api_key, api_url)
            if all_emails_df is not None and not all_emails_df.empty:
                break
            st.warning(f"Attempt {attempt + 1}: No emails found, retrying...")
            time.sleep(3)

        st.success(f"📊 Loaded {len(all_emails_df) if all_emails_df is not None else 0} emails from database")

        st.subheader("📧 Extracted Emails")

        if all_emails_df is not None and not all_emails_df.empty:
            display_df = all_emails_df[["email", "domain", "source_url", "smtp_verified"]].copy()
            display_df.columns = ["Email", "Domain", "Source URL", "SMTP Verified"]

            st.dataframe(
                display_df,
                use_container_width=True,
                hide_index=True
            )

            csv_data = create_download_csv(display_df)
            st.download_button(
                label="📥 Download CSV",
                data=csv_data,
                file_name="extracted_emails.csv",
                mime="text/csv",
                use_container_width=True
            )

            st.markdown("### 📊 Domain Analytics")

            chart = create_domain_chart(all_emails_df)
            if chart:
                st.plotly_chart(chart, use_container_width=True)
        else:
            st.info("No emails found in the database")

        st.markdown("### 📋 Recent Tasks")
        tasks_response = None
        try:
            tasks_response = requests.get(
                f"{api_url}/api/v1/tasks",
                params={"limit": len(urls)},
                headers={"X-API-Key": api_key},
                timeout=10
            )
            if tasks_response.status_code == 200:
                tasks = tasks_response.json()
                for task in tasks[:len(urls)]:
                    st.write(f"- {task['url'][:50]}... → **{task['status']}** ({task['total_found']} found)")
        except:
            pass

    st.markdown("---")
    st.caption("Built with Streamlit | Backend: FastAPI + Celery + PostgreSQL")


if __name__ == "__main__":
    main()