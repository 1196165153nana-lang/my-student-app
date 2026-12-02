import streamlit as st
import pandas as pd
import requests
import io

st.set_page_config(page_title="课时统计工具", layout="wide")

# ---------------------- 飞书多维表格读取函数 ----------------------
def get_feishu_bitable(app_id, app_secret, table_id):
    # 获取tenant_access_token
    url_token = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    res_token = requests.post(url_token, json={"app_id": app_id, "app_secret": app_secret})
    token = res_token.json()["tenant_access_token"]

    headers = {"Authorization": f"Bearer {token}"}
    records = []
    page_token = ""
    while True:
        url_record = f"https://open.feishu.cn/open-apis/bitable/v1/tables/{table_id}/records?page_token={page_token}&page_size=100"
        r = requests.get(url_record, headers=headers)
        data = r.json()
        items = data["data"]["items"]
        for item in items:
            f = item["fields"]
            row = {
                "姓名": f.get("姓名", ""),
                "dt": pd.to_datetime(f.get("日期", None), errors="coerce"),
                "课时": f.get("课时", ""),
            }
            records.append(row)
        if not data["data"].get("has_more"):
            break
        page_token = data["data"]["page_token"]
    df = pd.DataFrame(records)
    df["ym_str"] = df["dt"].apply(lambda d: d.strftime("%Y-%m") if pd.notna(d) else None)
    return df

# ---------------------- 加载配置 & 拉取数据 ----------------------
try:
    APP_ID = st.secrets["feishu"]["APP_ID"]
    APP_SECRET = st.secrets["feishu"]["APP_SECRET"]
    TABLE_ID = st.secrets["feishu"]["FEISHU_WORDBOOK_TABLE_ID"]
except Exception:
    st.error("secrets 配置缺失，请检查 .streamlit/secrets.toml")
    st.stop()

@st.cache_data(ttl=300)
def load_data():
    return get_feishu_bitable(APP_ID, APP_SECRET, TABLE_ID)

r_all = load_data()

tab1, tab2 = st.tabs(["原始数据预览", "导出月度课时透视表"])

with tab1:
    st.subheader("📋 原始数据")
    st.dataframe(r_all, use_container_width=True)

with tab2:
    months = sorted(r_all["ym_str"].dropna().unique().tolist(), reverse=True)
    if months:
        sel_ym = st.selectbox("选择导出月份", months, key="export_ym_select")
        m_sub = r_all[r_all["ym_str"] == sel_ym].copy()
        m_sub["day_str"] = m_sub["dt"].apply(lambda d: d.strftime("%m-%d") if pd.notna(d) else "")
        # ==========【修复Arrow string fill_value报错核心代码】==========
        m_sub["课时"] = pd.to_numeric(m_sub["课时"], errors="coerce")
        pivot_df = m_sub.pivot_table(index="姓名", columns="day_str", values="课时", aggfunc="sum")
        pivot_df = pivot_df.fillna(0)
        # ==============================================================
        st.dataframe(pivot_df, use_container_width=True)
        csv_buf = io.StringIO()
        pivot_df.to_csv(csv_buf, encoding="utf-8-sig")
        st.download_button(
            f"📥 下载 {sel_ym}_本月课时表.csv",
            csv_buf.getvalue().encode("utf-8-sig"),
            f"{sel_ym}_本月课时表.csv",
            "text/csv"
        )
    else:
        st.info("暂无有效月份数据，请检查飞书表格【日期】字段")
