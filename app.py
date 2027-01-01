# -*- coding: utf-8 -*-
import streamlit as st
import requests
import pandas as pd
import datetime
import calendar
import io
import time
import random
from collections import defaultdict

# -------------------------- 1. 核心安全配置 (从 Secrets 读取) --------------------------

APP_ID = st.secrets["FEISHU_APP_ID"]
APP_SECRET = st.secrets["FEISHU_APP_SECRET"]
APP_TOKEN = st.secrets["FEISHU_APP_TOKEN"]
TABLE_ID_STUDENTS = st.secrets["TABLE_ID_STUDENTS"]
TABLE_ID_RECORDS = st.secrets["TABLE_ID_RECORDS"]
TABLE_ID_TEMPLATES = st.secrets.get("TABLE_ID_TEMPLATES", "tblVdzXNHVgChrd2")

# 业务规则配置

REVIEW_DAYS = [1, 2, 3, 5, 7, 9, 12, 14, 17, 21]
LEARN_CONTENTS = ["单词", "大学单词", "雅思单词", "小学阅读", "初中阅读", "初中语法", "高中阅读", "高中完型", "长难句", "雅思", "托福", "四六级"]
WORD_ONLY_CONTENTS = ["单词", "旧数据补录", "导入"]
HOURS_OPTIONS = [float(x)/2 for x in range(1, 21)]
STATUS_OPTIONS = ["在读/上课", "停课/休假", "结课/毕业", "更换教练", "代课"]
RECORDABLE_STATUSES = ["在读/上课", "代课"]
GRADE_OPTIONS = ["未填写", "小学", "初一", "初二", "初三", "高一", "高二", "高三", "大学", "成人"]
ANIMAL_EMOJIS = ["🐱", "🐶", "🦊", "🐼", "🐨", "🐯", "🐰", "🦆", "🐸", "🦁"]
TEMPLATE_MARKER_NAME = "__FISHTEACHER_TEMPLATES__"
TEMPLATE_KEYS = [
    ("单词模板", "word_template", "tpl_word_area"),
    ("阅读模板", "reading_template", "tpl_reading_area"),
    ("长难句模板", "sentence_template", "tpl_sentence_area"),
]
DEFAULT_HOURS_BY_CONTENT = {}

if 'menu_choice' not in st.session_state:
    st.session_state['menu_choice'] = "首页"
if "undo_cache" not in st.session_state:
    st.session_state["undo_cache"] = None
if "word_template" not in st.session_state:
    st.session_state["word_template"] = ""
if "reading_template" not in st.session_state:
    st.session_state["reading_template"] = ""
if "sentence_template" not in st.session_state:
    st.session_state["sentence_template"] = ""

# -------------------------- 2. 核心工具函数 --------------------------

def get_tenant_access_token():
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    try:
        r = requests.post(url, json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10)
        return r.json().get("tenant_access_token")
    except Exception as e:
        print(f"获取token失败:{e}")
        return None

def fetch_feishu_data(table_id):
    if not table_id:
        return pd.DataFrame()
    token = get_tenant_access_token()
    if not token:
        return pd.DataFrame()
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records?page_size=500"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.get(url, headers=headers, timeout=15)
        items = r.json().get("data", {}).get("items", [])
        if not items:
            return pd.DataFrame()
        data = []
        for item in items:
            f = item["fields"]
            f["record_id"] = item["record_id"]
            data.append(f)
        return pd.DataFrame(data)
    except Exception as e:
        print(f"拉取数据异常:{e}")
        return pd.DataFrame()

def add_feishu_record(table_id, fields):
    token = get_tenant_access_token()
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    forbidden = ["record_id", "显示日期", "标签", "小计", "单价", "分类", "dt", "月份", "学习日期_dt", "dt_obj", "统计课型", "序号", "总课时(h)", "上课日期", "日期文字"]
    clean_f = {k: v for k, v in fields.items() if k not in forbidden}
    payload = {"fields": clean_f}
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=12)
        resp = r.json()
        print(f"【新增记录完整API返回】{resp}")
        return resp
    except Exception as e:
        print(f"新增记录异常:{e}")
        return {"code": -1}

def update_feishu_record(table_id, record_id, fields):
    token = get_tenant_access_token()
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records/{record_id}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        r = requests.put(url, headers=headers, json={"fields": fields}, timeout=12)
        return r.json()
    except Exception as e:
        print(f"更新记录异常:{e}")
        return {"code": -1}

def delete_feishu_record(table_id, record_id):
    token = get_tenant_access_token()
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records/{record_id}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.delete(url, headers=headers, timeout=12)
        resp = r.json()
        print(f"【删除记录API返回】{resp}")
        return resp
    except Exception as e:
        print(f"删除异常:{e}")
        return {"code":-1}

def safe_float(val, default=0.0):
    try:
        if val is None or val == "":
            return default
        num = float(val)
        return default if pd.isna(num) else num
    except Exception:
        return default

def get_default_hours(content, fallback=1.0):
    return DEFAULT_HOURS_BY_CONTENT.get(str(content).strip(), fallback)

def format_student_name_with_status(name, status):
    clean_name = str(name or "").strip()
    if not clean_name:
        return ""
    suffix_map = {
        "代课": "代课",
        "结课/毕业": "结课",
        "更换教练": "更换教练",
        "停课/休假": "停课",
    }
    tag = suffix_map.get(str(status or "").strip())
    if not tag:
        return clean_name
    if f"（{tag}）" in clean_name or f"({tag})" in clean_name:
        return clean_name
    return f"{clean_name}（{tag}）"

def adjust_student_remaining_hours(student_name, delta_hours):
    if not student_name or student_name == TEMPLATE_MARKER_NAME:
        return False, "无效学员"
    delta = float(delta_hours)
    if abs(delta) < 1e-9:
        return True, "课时无变化"
    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    if s_df.empty or "姓名" not in s_df.columns:
        return False, "未找到学员表数据"
    matched = s_df[s_df["姓名"] == student_name]
    if matched.empty:
        return False, f"学员表不存在：{student_name}"
    row = matched.iloc[0]
    record_id = row.get("record_id")
    if not record_id:
        return False, "缺少 record_id"
    old_rem = safe_float(row.get("剩余课时", 0.0), 0.0)
    new_rem = round(max(0.0, old_rem + delta), 2)
    resp = update_feishu_record(TABLE_ID_STUDENTS, record_id, {"剩余课时": new_rem})
    if resp.get("code") == 0:
        return True, f"{old_rem:.1f} -> {new_rem:.1f}"
    return False, f"更新剩余课时失败：{resp}"

def sync_templates_from_feishu(force_widget_sync=False):
    """每次进入名册或刷新后都从 textdemo 表读取最新模板，保证离线/刷新后不丢失。"""
    loaded_map = {
        "word_template": "",
        "reading_template": "",
        "sentence_template": "",
    }
    found_any = False

    if TABLE_ID_TEMPLATES:
        t_df = fetch_feishu_data(TABLE_ID_TEMPLATES)
        if not t_df.empty and {"模板类型", "模板内容"}.issubset(t_df.columns):
            for label, state_key, _ in TEMPLATE_KEYS:
                matched = t_df[t_df["模板类型"] == label]
                if not matched.empty:
                    loaded_map[state_key] = str(matched.iloc[0].get("模板内容", "") or "")
                    found_any = True

    if not found_any:
        s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
        if not s_df.empty and "姓名" in s_df.columns:
            matched = s_df[s_df["姓名"] == TEMPLATE_MARKER_NAME]
            if not matched.empty:
                row = matched.iloc[0]
                loaded_map["word_template"] = str(row.get("单词模板", "") or "")
                loaded_map["reading_template"] = str(row.get("阅读模板", "") or "")
                loaded_map["sentence_template"] = str(row.get("长难句模板", "") or "")

    for _, state_key, area_key in TEMPLATE_KEYS:
        st.session_state[state_key] = loaded_map[state_key]
        if force_widget_sync or area_key not in st.session_state:
            st.session_state[area_key] = loaded_map[state_key]

def save_templates_to_feishu(word_tpl, reading_tpl, sentence_tpl):
    st.session_state["word_template"] = word_tpl
    st.session_state["reading_template"] = reading_tpl
    st.session_state["sentence_template"] = sentence_tpl

    values_by_label = {
        "单词模板": word_tpl,
        "阅读模板": reading_tpl,
        "长难句模板": sentence_tpl,
    }

    if TABLE_ID_TEMPLATES:
        t_df = fetch_feishu_data(TABLE_ID_TEMPLATES)
        all_ok = True
        for label, content in values_by_label.items():
            row_fields = {"模板类型": label, "模板内容": content}
            if not t_df.empty and "模板类型" in t_df.columns:
                matched = t_df[t_df["模板类型"] == label]
                if not matched.empty:
                    resp = update_feishu_record(TABLE_ID_TEMPLATES, matched.iloc[0]["record_id"], row_fields)
                    if resp.get("code") != 0:
                        all_ok = False
                    continue
            resp = add_feishu_record(TABLE_ID_TEMPLATES, row_fields)
            if resp.get("code") != 0:
                all_ok = False
        return all_ok

    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    fields = {
        "姓名": TEMPLATE_MARKER_NAME,
        "单词模板": word_tpl,
        "阅读模板": reading_tpl,
        "长难句模板": sentence_tpl,
    }
    if not s_df.empty and "姓名" in s_df.columns:
        matched = s_df[s_df["姓名"] == TEMPLATE_MARKER_NAME]
        if not matched.empty:
            rec_id = matched.iloc[0]["record_id"]
            resp = update_feishu_record(TABLE_ID_STUDENTS, rec_id, fields)
            return resp.get("code") == 0
    resp = add_feishu_record(TABLE_ID_STUDENTS, fields)
    return resp.get("code") == 0

def render_template_block(title, state_key, area_key):
    st.markdown(f"**{title}**")
    updated_val = st.text_area(title, height=220, key=area_key, label_visibility="collapsed")
    st.session_state[state_key] = updated_val
    st.code(updated_val, language=None)
    return updated_val

# ========= 单价与扣费逻辑 =========

def get_unit_price(content):
    """
    三档划分（按最新价目表）：
    - 45：初中阅读
    - 50：大学单词、雅思单词、高中阅读、高中完型、初中语法、长难句、雅思、托福、四六级
    - 40：单词、小学阅读、旧数据补录、导入
    """
    s = str(content).strip()
    if s in ["初中阅读"]:
        return 45
    if s in ["大学单词", "雅思单词", "高中阅读", "高中完型", "初中语法", "长难句", "雅思", "托福", "四六级"]:
        return 50
    if s in ["单词", "小学阅读", "旧数据补录", "导入"]:
        return 40
    return 40

def get_content_tier_label(content):
    """按课型生成对应的档位标注，如：50档-雅思单词、50档-长难句、45档-初中阅读。"""
    s = str(content).strip()
    if not s:
        return "未填写"
    return f"{get_unit_price(s)}档-{s}"

def calc_subtotal(row):
    """
    扣费小计逻辑：
    - 常规按 课时 * 单价 计算
    """
    hours = safe_float(row.get("课时", 0.0), 0.0)
    price = get_unit_price(row.get("学习内容", ""))
    return hours * price

def generate_wechat_msg(name, review_date, learn_dates):
    rv_date_str = review_date.strftime("%m月%d日")
    sorted_ln = sorted(list(set(learn_dates)))
    ln_dates_str = "\n".join([datetime.datetime.strptime(d, "%Y-%m-%d").strftime("%m月%d日单词学习内容") for d in sorted_ln])
    return f"【21天抗遗忘单词复习提醒】\n\n{rv_date_str}复习内容为：\n\n{ln_dates_str}\n\n请{name}同学抽出时间复习 巩固单词印象 加油哦💪期待下次的课堂哦"

def execute_undo():
    cache = st.session_state.get("undo_cache")
    if not (isinstance(cache, dict) and "action" in cache):
        return False, "无缓存操作"
    action = cache["action"]
    table_id = cache["table_id"]
    record_id = cache.get("record_id")
    origin_fields = cache.get("origin_fields")
    forbidden_undo_keys = ["record_id","dt_obj","月份","日期文字","小计","单价","统计课型","序号"]
    if origin_fields:
        origin_fields = {k:v for k,v in origin_fields.items() if k not in forbidden_undo_keys}
    if action == "add":
        if not record_id:
            return False, "add操作无record_id"
        res = delete_feishu_record(table_id, record_id)
        if res.get("code") ==0:
            return True, "撤销新增成功，已删除记录"
        else:
            return False, f"删除失败:{res}"
    elif action == "delete":
        if not origin_fields:
            return False, "delete操作缺少原始字段"
        res = add_feishu_record(table_id, origin_fields)
        if res.get("code") ==0:
            if table_id == TABLE_ID_RECORDS:
                adjust_student_remaining_hours(origin_fields.get("姓名"), -safe_float(origin_fields.get("课时", 0.0), 0.0))
            return True, "撤销删除成功，已恢复记录"
        else:
            return False, f"恢复新增失败:{res}"
    return False, "未知操作类型"

# -------------------------- 3. 全局页面样式 --------------------------
st.set_page_config(page_title="FishTeacher", layout="wide", page_icon="🐟")
st.markdown("""
<style>
.block-container { max-width: 1400px !important; padding-top: 1rem !important; padding-left:2rem; padding-right:2rem; }
@media (max-width: 768px) {
    [data-testid="column"] { width: 100% !important; flex: 1 1 100% !important; min-width: 100% !important; }
}
div.stButton > button {
    width: 330px !important;
    height: 100px !important;
    margin: 0 auto 15px auto !important;
    font-size: 22px !important;
    font-weight: bold !important;
    color: #FFFFFF !important;
    background-color: #21242c !important;
    border: 2px solid #5289f7 !important;
    border-radius: 20px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: flex-start !important;
    padding-left: 25px !important;
    box-shadow: 0px 4px 10px rgba(0, 0, 0, 0.3) !important;
}
div.stButton > button:active {
    background-color: #5289f7 !important;
}
.brand-title { font-size: 32px; font-weight: bold; text-align: center; margin-bottom: 10px; }
.brand-desc { font-size: 10px; color:#666666; text-align: center; margin-bottom: 15px; }
footer {visibility: hidden;}
div[data-testid="stDataFrame"] { background-color: #ffffff !important; }
div[data-testid="stDataFrame"] table { background-color: #ffffff !important; }
div[data-testid="stDataFrame"] th { background-color: #f7f9fc !important; color: #000000 !important; }
div[data-testid="stDataFrame"] td { background-color: #ffffff !important; color: #000000 !important; }
</style>
""", unsafe_allow_html=True)

st.markdown('<p class="brand-title">🐟 FishTeacher</p>', unsafe_allow_html=True)
st.markdown('<p class="brand-desc">🐟掌上拇指便捷管理</p>', unsafe_allow_html=True)

def back_home():
    st.session_state["menu_choice"] = "首页"
    st.rerun()

# --- 首页菜单 ---

if st.session_state['menu_choice'] == "首页":
    st.markdown("# 🐟 FishTeacher")
    st.markdown("掌上拇指便捷管理")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🔍 复习提醒"): st.session_state['menu_choice'] = "提醒"; st.rerun()
        if st.button("📊 账目&明细"): st.session_state['menu_choice'] = "account"; st.rerun()
        if st.button("👥 学生档案"): st.session_state['menu_choice'] = "名册"; st.rerun()
    with col2:
        if st.button("📝 快速录课"): st.session_state['menu_choice'] = "录入"; st.rerun()
        if st.button("📄 导出21天"): st.session_state['menu_choice'] = "导出"; st.rerun()
        if st.button("📥 批量数据导入"): st.session_state['menu_choice'] = "导入"; st.rerun()
        if st.button("📖单词带背流程"): st.session_state['menu_choice'] = "wordflow"; st.rerun()

# --- 复习提醒模块 ---

elif st.session_state['menu_choice'] == "提醒":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("🔍复习提醒")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if not r_df.empty:
        r_df['dt'] = pd.to_datetime(r_df['学习日期'], unit='ms', errors='coerce').dt.date
        q_date = st.date_input("选择提醒日期", datetime.date.today())
        target_s = st.selectbox("指定学员", ["全部学生"] + sorted(r_df['姓名'].unique().tolist()))
        reminders = {}
        for _, row in r_df.iterrows():
            if row['学习内容'] in WORD_ONLY_CONTENTS:
                diff = (q_date - row['dt']).days + 1
                if diff in REVIEW_DAYS:
                    n = row['姓名']
                    if target_s != "全部学生" and n != target_s:
                        continue
                    if n not in reminders:
                        reminders[n] = []
                    reminders[n].append(row['dt'].strftime("%Y-%m-%d"))
        if reminders:
            for name, dates in reminders.items():
                with st.container(border=True):
                    st.markdown(f"👤 **{name}**")
                    st.code(generate_wechat_msg(name, q_date, dates), language=None)
        else:
            st.info("今日该学生无复习任务")

# --- 账目&明细 ---

elif st.session_state['menu_choice'] == "account":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📊账目&明细")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df.empty:
        st.info("暂无上课记录")
    else:
        r_df['dt_obj'] = pd.to_datetime(r_df['学习日期'], unit='ms', errors='coerce')
        r_df['月份'] = r_df['dt_obj'].dt.strftime('%Y-%m')
        r_df['日期文字'] = r_df['dt_obj'].dt.strftime('%Y-%m-%d')
        target_m = st.selectbox("📅 选择月份", sorted(r_df['月份'].unique(), reverse=True))
        m_df = r_df[r_df['月份'] == target_m].copy()
        m_df['单价'] = m_df['学习内容'].apply(get_unit_price)
        m_df['课时'] = pd.to_numeric(m_df['课时'], errors="coerce").fillna(0)
        m_df['小计'] = m_df.apply(calc_subtotal, axis=1)
        col_metric_1, col_metric_2 = st.columns(2)
        with col_metric_1:
            st.metric("💰 本月总薪资", f"¥{m_df['小计'].sum():,.0f}")
        with col_metric_2:
            st.metric("⌛ 本月总课时", f"{m_df['课时'].sum():.1f} h")
        st.markdown("**📊 按单价合并统计**")
        price_group = m_df.groupby("单价").agg(
            总课时=("课时", "sum"),
            总金额=("小计", "sum"),
            包含课型=("学习内容", lambda x: "、".join(sorted(set(x.tolist()))))
        ).reset_index()
        price_group = price_group.sort_values("单价", ascending=False)
        price_group = price_group[["单价", "包含课型", "总课时", "总金额"]]
        st.dataframe(price_group, use_container_width=True, hide_index=True)
        st.divider()
        col_stat, col_log = st.columns([5,5])
        with col_stat:
            st.subheader("📋 学生月度统计")
            def merge_course_name(c):
                if c in ["单词", "旧数据补录", "导入"]:
                    return "单词课(合并)"
                return c
            m_df['统计课型'] = m_df['学习内容'].apply(merge_course_name)
            sum_df = m_df.groupby(["姓名","统计课型"]).agg({"课时":"sum","小计":"sum"}).reset_index()
            stu_total = m_df.groupby("姓名").agg({"课时":"sum","小计":"sum"}).reset_index()
            final_df = pd.merge(stu_total, sum_df[["姓名","统计课型","课时","小计"]], on="姓名", how="left")
            final_df.insert(0,"序号", range(1, len(final_df)+1))
            st.dataframe(final_df, use_container_width=True, hide_index=True, height=340)
            st.markdown("---")
            sel_stu = st.selectbox("🔍 选择学生查看当月明细", ["请选择"] + sorted(m_df["姓名"].unique()))
            if sel_stu != "请选择":
                detail_df = m_df[m_df["姓名"] == sel_stu].sort_values("日期文字", ascending=False)
                st.dataframe(detail_df[["日期文字","学习内容","课时","单价","小计"]], use_container_width=True, hide_index=True)
        with col_log:
            st.subheader("📜 全部流水记录")
            st.dataframe(m_df[["姓名","日期文字","学习内容","课时","单价","小计"]], use_container_width=True, hide_index=True, height=400)
            st.divider()
            tab_del, tab_edit = st.tabs(["🗑 删除上课记录","✏ 修改上课记录(日期/内容/课时)"])
            with tab_del:
                del_row = None
                del_sel_stu = st.selectbox("1.选择学生", ["请选择"] + sorted(m_df["姓名"].unique()), key="del_acc_stu")
                if del_sel_stu != "请选择":
                    del_sub = m_df[m_df["姓名"] == del_sel_stu].sort_values("日期文字", ascending=False)
                    del_date_list = del_sub["日期文字"].tolist()
                    del_sel_date = st.selectbox("2.选择上课日期", ["请选择"] + del_date_list, key="del_acc_date")
                    if del_sel_date != "请选择":
                        del_row = del_sub[del_sub["日期文字"] == del_sel_date].iloc[0]
                        st.info(f"待删除：{del_sel_stu}｜{del_sel_date}｜{del_row['学习内容']}｜{del_row['课时']}h")
                if st.checkbox("确认删除本条记录", disabled=(del_row is None), key="chk_del_acc"):
                    if st.button("执行删除", key="btn_del_acc"):
                        st.session_state["undo_cache"] = {
                            "action":"delete",
                            "table_id":TABLE_ID_RECORDS,
                            "record_id": del_row["record_id"],
                            "origin_fields": del_row.to_dict()
                        }
                        res = delete_feishu_record(TABLE_ID_RECORDS, del_row["record_id"])
                        if res.get("code") == 0:
                            adjust_student_remaining_hours(del_sel_stu, float(del_row["课时"]))
                        st.toast("🗑 记录已删除，下方支持撤销", icon="⚠️")
                        time.sleep(1)
                        st.rerun()
            with tab_edit:
                edit_target = None
                edit_sel_stu = st.selectbox("1.选择学生", ["请选择"] + sorted(m_df["姓名"].unique()), key="edit_acc_stu")
                if edit_sel_stu != "请选择":
                    edit_sub = m_df[m_df["姓名"] == edit_sel_stu].sort_values("日期文字", ascending=False)
                    edit_date_list = edit_sub["日期文字"].tolist()
                    edit_sel_date = st.selectbox("2.选择上课日期", ["请选择"] + edit_date_list, key="edit_acc_date")
                    if edit_sel_date != "请选择":
                        edit_target = edit_sub[edit_sub["日期文字"] == edit_sel_date].iloc[0]
                        st.info(f"当前：{edit_target['日期文字']}｜{edit_target['学习内容']}｜{edit_target['课时']} h")
                if edit_target is not None:
                    old_content = edit_target["学习内容"]
                    old_h = float(edit_target["课时"])
                    old_d = edit_target["dt_obj"].date()
                    idx_c = LEARN_CONTENTS.index(old_content) if old_content in LEARN_CONTENTS else 0
                    idx_h = HOURS_OPTIONS.index(old_h) if old_h in HOURS_OPTIONS else 1
                    new_d = st.date_input("修改上课日期", value=old_d, key="edit_acc_newdate")
                    new_c = st.selectbox("修改学习内容", LEARN_CONTENTS, index=idx_c, key="edit_acc_newcontent")
                    new_h = st.selectbox("修改课时时长", HOURS_OPTIONS, index=idx_h, key="edit_acc_newhour")
                    if st.button("💾保存修改", key="btn_save_edit_acc"):
                        all_rec = fetch_feishu_data(TABLE_ID_RECORDS)
                        dup = False
                        if not all_rec.empty:
                            all_rec["parse_dt"] = pd.to_datetime(all_rec["学习日期"], unit='ms', errors="coerce").dt.date
                            cond = (all_rec["姓名"] == edit_sel_stu) & (all_rec["parse_dt"] == new_d) & (all_rec["record_id"] != edit_target["record_id"])
                            if all_rec[cond].shape[0]>0:
                                dup=True
                        if dup:
                            st.toast(f"⚠️ {edit_sel_stu}该日期已有课程，不可重复", icon="⚠️")
                        else:
                            ts = int(datetime.datetime.combine(new_d, datetime.time()).timestamp()*1000)
                            res = update_feishu_record(TABLE_ID_RECORDS, edit_target["record_id"], {"学习日期":ts,"学习内容":new_c,"课时":new_h})
                            if res.get("code") == 0:
                                adjust_student_remaining_hours(edit_target["姓名"], old_h - float(new_h))
                            emoji = random.choice(ANIMAL_EMOJIS)
                            st.toast(f"{emoji} 修改成功", icon="✅")
                            time.sleep(1)
                            st.rerun()
        st.divider()
        st.subheader("↩️ 撤销上一步操作")
        cache_exist = isinstance(st.session_state.get("undo_cache"), dict)
        if cache_exist:
            st.success(f"✅ 存在待撤销操作：{st.session_state['undo_cache']['action']}")
        else:
            st.warning("⚠️ 无待撤销缓存")
        chk1 = st.checkbox("启用撤销操作", disabled=not cache_exist, key="chk_undo_acc1")
        chk2 = st.checkbox("确认执行撤销", disabled=not chk1, key="chk_undo_acc2")
        if st.button("✅执行撤销", disabled=not chk2):
            ok, msg = execute_undo()
            if ok:
                st.toast(f"✅{msg}", icon="✅")
            else:
                st.toast(f"❌{msg}", icon="❌")
            st.session_state["undo_cache"] = None
            time.sleep(0.8)
            st.rerun()

# --- 快速录课：全部垂直排布，去掉tabs ---

elif st.session_state['menu_choice'] == "录入":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📝快速录课")
    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    active_s = sorted(
        s_df[s_df['状态'].isin(RECORDABLE_STATUSES)]['姓名'].dropna().unique().tolist()
    ) if (not s_df.empty and '状态' in s_df.columns and '姓名' in s_df.columns) else []
    st.subheader("📝 新增录课")
    name = st.selectbox("学生姓名", active_s, key="in_name")
    date = st.date_input("上课日期", key="in_date")
    content = st.selectbox("内容", LEARN_CONTENTS, key="in_content")
    default_h = get_default_hours(content, fallback=1.0)
    hour_idx = HOURS_OPTIONS.index(default_h) if default_h in HOURS_OPTIONS else 1
    with st.form("in"):
        hour = st.selectbox("课时", HOURS_OPTIONS, index=hour_idx, key=f"in_hour_{content}")
        submit = st.form_submit_button("确认录入")
        if submit:
            if not name:
                st.toast("⚠️ 请先选择学生姓名", icon="⚠️")
                st.stop()
            real_time_record_df = fetch_feishu_data(TABLE_ID_RECORDS)
            duplicate = False
            if not real_time_record_df.empty:
                real_time_record_df["parse_date"] = pd.to_datetime(real_time_record_df["学习日期"], unit='ms', errors='coerce').dt.date
                filter_cond = (real_time_record_df["姓名"] == name) & (real_time_record_df["parse_date"] == date)
                if real_time_record_df[filter_cond].shape[0] > 0:
                    duplicate = True
            if duplicate:
                st.toast(f"⚠️ 重复录入：{name} 在 {date} 已经存在一节课！同一天只能录入1节课", icon="⚠️")
            else:
                ts = int(datetime.datetime.combine(date, datetime.time()).timestamp() * 1000)
                new_fields = {"姓名": name, "学习日期": ts, "学习内容": content, "课时": hour}
                resp = add_feishu_record(TABLE_ID_RECORDS, new_fields)
                if resp.get("code") != 0:
                    st.toast(f"❌ 录入接口报错：{resp.get('msg','未知错误')}", icon="❌")
                else:
                    adjust_student_remaining_hours(name, -float(hour))
                    emoji = random.choice(ANIMAL_EMOJIS)
                    st.toast(f"{emoji} 同步成功", icon="✅")
                    time.sleep(1); st.rerun()
    st.divider()
    st.subheader("✏️ 修改上课记录(日期/内容/课时)")
    r_df_edit = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df_edit.empty:
        st.info("暂无上课记录")
    else:
        r_df_edit['dt_obj'] = pd.to_datetime(r_df_edit['学习日期'], unit='ms', errors='coerce')
        r_df_edit['日期文字'] = r_df_edit['dt_obj'].dt.strftime('%Y-%m-%d')
        edit_target = None
        e_stu = st.selectbox("1.选择学生", ["请选择学生"] + sorted(r_df_edit['姓名'].unique().tolist()), key="edit_in_stu")
        if e_stu != "请选择学生":
            e_stu_rec = r_df_edit[r_df_edit["姓名"] == e_stu].sort_values("日期文字", ascending=False)
            e_date_opt = e_stu_rec["日期文字"].tolist()
            e_date_sel = st.selectbox("2.选择上课日期", ["请选择日期"] + e_date_opt, key="edit_in_date")
            if e_date_sel != "请选择日期":
                edit_target = r_df_edit[(r_df_edit["姓名"] == e_stu) & (r_df_edit["日期文字"] == e_date_sel)].iloc[0]
                st.info(f"当前：{edit_target['日期文字']}｜{edit_target['学习内容']}｜{edit_target['课时']} h")
        if edit_target is not None:
            old_c = edit_target["学习内容"]
            old_h = float(edit_target["课时"])
            old_d = edit_target["dt_obj"].date()
            idx_c = LEARN_CONTENTS.index(old_c) if old_c in LEARN_CONTENTS else 0
            idx_h = HOURS_OPTIONS.index(old_h) if old_h in HOURS_OPTIONS else 1
            new_d = st.date_input("修改上课日期", value=old_d, key="edit_in_newdate")
            new_c = st.selectbox("修改学习内容", LEARN_CONTENTS, index=idx_c, key="edit_in_content")
            new_h = st.selectbox("修改课时时长", HOURS_OPTIONS, index=idx_h, key="edit_in_hour")
            if st.button("💾 保存修改", key="btn_save_edit_in"):
                all_rec = fetch_feishu_data(TABLE_ID_RECORDS)
                duplicate = False
                if not all_rec.empty:
                    all_rec["parse_date"] = pd.to_datetime(all_rec["学习日期"], unit='ms', errors='coerce').dt.date
                    dup_cond = (all_rec["姓名"] == e_stu) & (all_rec["parse_date"] == new_d) & (all_rec["record_id"] != edit_target["record_id"])
                    if all_rec[dup_cond].shape[0] > 0:
                        duplicate = True
                if duplicate:
                    st.toast(f"⚠️ 重复：{e_stu} 在 {new_d} 已经有一节课！", icon="⚠️")
                else:
                    ts = int(datetime.datetime.combine(new_d, datetime.time()).timestamp() * 1000)
                    update_fields = {"学习日期": ts, "学习内容": new_c, "课时": new_h}
                    resp = update_feishu_record(TABLE_ID_RECORDS, edit_target["record_id"], update_fields)
                    if resp.get("code") == 0:
                        adjust_student_remaining_hours(edit_target["姓名"], old_h - float(new_h))
                        emoji = random.choice(ANIMAL_EMOJIS)
                        st.toast(f"{emoji} 修改成功！", icon="✅")
                        time.sleep(1); st.rerun()
                    else:
                        st.toast("❌ 修改失败，请检查网络", icon="❌")
    st.divider()
    st.subheader("🗑️ 删除上课记录")
    r_df_del = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df_del.empty:
        st.info("暂无上课记录")
    else:
        r_df_del['dt_obj'] = pd.to_datetime(r_df_del['学习日期'], unit='ms', errors='coerce')
        r_df_del['日期文字'] = r_df_del['dt_obj'].dt.strftime('%Y-%m-%d')
        target_row_del = None
        del_stu = st.selectbox("1.选择学生", ["请选择学生"] + sorted(r_df_del['姓名'].unique().tolist()), key="del_in_stu")
        if del_stu != "请选择学生":
            stu_rec = r_df_del[r_df_del["姓名"] == del_stu].sort_values("日期文字", ascending=False)
            date_opt = stu_rec["日期文字"].tolist()
            del_dt = st.selectbox("2.选择上课日期", ["请选择日期"] + date_opt, key="del_in_date")
            if del_dt != "请选择日期":
                target_row_del = r_df_del[(r_df_del["姓名"] == del_stu) & (r_df_del["日期文字"] == del_dt)].iloc[0]
                st.info(f"待删除：{del_stu}｜{del_dt}｜{target_row_del['学习内容']}｜{target_row_del['课时']}h")
        confirm_del_check = st.checkbox("确认删除本条上课记录", disabled=(target_row_del is None), key="chk_del_in")
        if confirm_del_check and st.button("执行删除", key="btn_del_in"):
            st.session_state["undo_cache"] = {
                "action":"delete","table_id":TABLE_ID_RECORDS,
                "record_id":target_row_del["record_id"],"origin_fields": target_row_del.to_dict()
            }
            res = delete_feishu_record(TABLE_ID_RECORDS, target_row_del["record_id"])
            if res.get("code") == 0:
                adjust_student_remaining_hours(del_stu, float(target_row_del["课时"]))
            st.toast("🗑️ 记录已删除，前往账目页面执行撤销恢复", icon="⚠️")
            time.sleep(1); st.rerun()

# --- 学生档案 ---

elif st.session_state['menu_choice'] == "名册":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("👥学生档案")
    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    sync_templates_from_feishu(force_widget_sync=False)

    stu_only_df = pd.DataFrame()
    if not s_df.empty and "姓名" in s_df.columns:
        stu_only_df = s_df[s_df["姓名"] != TEMPLATE_MARKER_NAME].copy()

    with st.expander("➕ 添加新学员", expanded=True):
        with st.form("add"):
            n = st.text_input("姓名")
            grade = st.selectbox("年级", GRADE_OPTIONS)
            s = st.selectbox("状态", STATUS_OPTIONS)
            col_h1, col_h2 = st.columns(2)
            with col_h1:
                init_total_h = st.number_input("总课时", min_value=0.0, step=0.5, value=0.0, format="%.1f")
            with col_h2:
                init_rem_h = st.number_input("剩余课时", min_value=0.0, step=0.5, value=0.0, format="%.1f")
            info = st.text_area("基础档案信息")
            if st.form_submit_button("确认入库"):
                if n:
                    final_name = format_student_name_with_status(n, s)
                    fresh_student_df = fetch_feishu_data(TABLE_ID_STUDENTS)
                    existing_names = set(fresh_student_df['姓名'].tolist()) if (not fresh_student_df.empty and '姓名' in fresh_student_df.columns) else set()
                    if final_name in existing_names or n.strip() in existing_names:
                        st.toast(f"⚠️ 学生【{final_name}】档案已存在，不可重复新建！", icon="⚠️")
                    else:
                        new_stu_fields = {
                            "姓名": final_name,
                            "年级": grade,
                            "状态": s,
                            "总课时": float(init_total_h),
                            "剩余课时": float(init_rem_h),
                            "基础信息": info,
                        }
                        resp = add_feishu_record(TABLE_ID_STUDENTS, new_stu_fields)
                        record_id = resp.get("data",{}).get("record_id")
                        st.session_state["undo_cache"] = {
                            "action":"add","table_id":TABLE_ID_STUDENTS,
                            "record_id": record_id,"origin_fields": new_stu_fields
                        }
                        emoji = random.choice(ANIMAL_EMOJIS)
                        st.toast(f"{emoji} 学员【{final_name}】入库成功，下方可执行撤销", icon="✅")
                        time.sleep(1); st.rerun()

    if not stu_only_df.empty:
        ts = st.selectbox("📂 编辑/查看学生档案", ["未选择"] + sorted(stu_only_df['姓名'].tolist()))
        if ts != "未选择":
            data = stu_only_df[stu_only_df['姓名'] == ts].iloc[0]
            with st.container(border=True):
                current_grade = data.get("年级", "未填写")
                idx_g = GRADE_OPTIONS.index(current_grade) if current_grade in GRADE_OPTIONS else 0
                ng = st.selectbox("年级", GRADE_OPTIONS, index=idx_g)
                ns = st.selectbox("状态", STATUS_OPTIONS, index=STATUS_OPTIONS.index(data['状态']) if data['状态'] in STATUS_OPTIONS else 0)

                old_total_h = safe_float(data.get("总课时", 0.0), 0.0)
                old_rem_h = safe_float(data.get("剩余课时", 0.0), 0.0)

                c_h1, c_h2 = st.columns(2)
                with c_h1:
                    nt = st.number_input("总课时", min_value=0.0, step=0.5, value=float(old_total_h), format="%.1f", key=f"total_h_{ts}")
                with c_h2:
                    nr = st.number_input("剩余课时（增加将自动累加到总课时）", min_value=0.0, step=0.5, value=float(old_rem_h), format="%.1f", key=f"rem_h_{ts}")

                ni = st.text_area("信息文本框", value=data.get('基础信息', ""), height=200)
                c1, c2 = st.columns(2)
                if c1.button("💾 保存档案内容"):
                    added_h = float(nr) - float(old_rem_h)
                    final_total_h = float(nt) + added_h if added_h > 0 else float(nt)
                    updated_name = format_student_name_with_status(ts, ns) if ns == "代课" else ts
                    update_feishu_record(
                        TABLE_ID_STUDENTS,
                        data['record_id'],
                        {
                            "姓名": updated_name,
                            "年级": ng,
                            "状态": ns,
                            "总课时": final_total_h,
                            "剩余课时": float(nr),
                            "基础信息": ni,
                        },
                    )
                    emoji = random.choice(ANIMAL_EMOJIS)
                    st.toast(f"{emoji} 档案已更新", icon="✅")
                    time.sleep(1); st.rerun()
                if c2.button("🗑️ 彻底删除学生"):
                    st.session_state["undo_cache"] = {
                        "action":"delete","table_id":TABLE_ID_STUDENTS,
                        "record_id":data["record_id"],"origin_fields": data.to_dict()
                    }
                    delete_feishu_record(TABLE_ID_STUDENTS, data['record_id'])
                    st.toast("⚠️ 学员已删除，下方可执行撤销", icon="⚠️")
                    time.sleep(1); st.rerun()

    st.divider()
    st.subheader("📝 文字模板保存")
    word_tpl_val = render_template_block("单词模板", "word_template", "tpl_word_area")
    reading_tpl_val = render_template_block("阅读模板", "reading_template", "tpl_reading_area")
    sentence_tpl_val = render_template_block("长难句模板", "sentence_template", "tpl_sentence_area")
    if st.button("💾 保存模板", key="btn_save_templates"):
        ok = save_templates_to_feishu(word_tpl_val, reading_tpl_val, sentence_tpl_val)
        sync_templates_from_feishu(force_widget_sync=True)
        emoji = random.choice(ANIMAL_EMOJIS)
        if ok:
            st.toast(f"{emoji} 模板已同步到 textdemo", icon="✅")
        else:
            st.toast("⚠️ 写入 textdemo 失败，请检查字段名（模板类型、模板内容）", icon="⚠️")
        time.sleep(0.8); st.rerun()

    st.divider()
    st.subheader("↩️ 撤销上一步操作")
    cache_exist = isinstance(st.session_state.get("undo_cache"), dict)
    if cache_exist:
        st.success(f"✅ 当前可撤销：{st.session_state['undo_cache']['action']}")
    else:
        st.warning("⚠️ 暂无待撤销操作")
    chk_undo_enable = st.checkbox("启用撤销操作", disabled=not cache_exist, key="chk_undo_enable_stu")
    chk_undo_confirm = st.checkbox("确认执行撤销", disabled=not chk_undo_enable, key="chk_undo_confirm_stu")
    if st.button("✅ 执行撤销", disabled= not (chk_undo_enable and chk_undo_confirm)):
        ok, msg = execute_undo()
        if ok:
            st.toast(f"✅ {msg}", icon="✅")
        else:
            st.toast(f"❌ {msg}", icon="❌")
        st.session_state["undo_cache"] = None
        time.sleep(0.8); st.rerun()

# --- 导出21天表 + 本月课时表格 ---

elif st.session_state['menu_choice'] == "导出":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📄导出功能")
    r_all = fetch_feishu_data(TABLE_ID_RECORDS)
    stu_df_all = fetch_feishu_data(TABLE_ID_STUDENTS)
    stu_grade_map = dict()
    stu_status_map = dict()
    if not stu_df_all.empty:
        for _,row in stu_df_all.iterrows():
            if row.get("姓名") == TEMPLATE_MARKER_NAME:
                continue
            stu_grade_map[row["姓名"]] = row.get("年级","未填写")
            stu_status_map[row["姓名"]] = row.get("状态","")
    if r_all.empty:
        st.info("暂无上课记录，无法导出")
    else:
        r_all['dt'] = pd.to_datetime(r_all['学习日期'], unit='ms', errors='coerce').dt.date
        r_all['ym_str'] = r_all['dt'].apply(lambda x:x.strftime("%Y-%m") if pd.notna(x) else None)
        tab1, tab2 = st.tabs(["📄 导出21天抗遗忘表","📊 导出本月课时表格(行学生，列日期)"])
        with tab1:
            target = st.selectbox("学员", sorted(r_all['姓名'].unique().tolist()))
            sub = r_all[r_all['姓名'] == target].sort_values("dt")
            output = [["21天表","",""], [f"姓名：{target}","",""], ["日期","复习","新学","第1天","第2天","第3天","第5天","第7天","第9天","第12天","第14天","第17天","第21天"]]
            for _, row in sub.iterrows():
                ld = row['dt']
                rvs = [(ld + datetime.timedelta(days=d-1)).strftime("%Y/%m/%d") for d in REVIEW_DAYS]
                output.append([ld.strftime("%Y/%m/%d"),"",""] + rvs)
            preview_df = pd.DataFrame(output[2:])
            st.subheader("👁️ 表格预览")
            st.dataframe(preview_df, use_container_width=True, hide_index=True, height=350)
            if st.button("生成21天表格"):
                buf = io.StringIO()
                pd.DataFrame(output).to_csv(buf, index=False, header=False, encoding="utf-8-sig")
                st.download_button(f"📥 下载 {target}_21天表.csv", buf.getvalue().encode("utf-8-sig"), f"{target}_21天表.csv", "text/csv")
                emoji = random.choice(ANIMAL_EMOJIS)
                st.toast(f"{emoji} 21天表格已生成，请下载", icon="✅")
        with tab2:
            ym_list = sorted([x for x in r_all['ym_str'].unique() if x is not None], reverse=True)
            sel_month = st.selectbox("选择要导出的月份", ym_list)
            df_month = r_all[r_all['ym_str'] == sel_month].copy()
            df_month["date_short"] = df_month["dt"].apply(lambda d:d.strftime("%m.%d"))
            stu_date_h = defaultdict(lambda:defaultdict(float))
            stu_total = defaultdict(float)
            all_stus = set()
            for _,row in df_month.iterrows():
                sname = row["姓名"]
                dshort = row["date_short"]
                h = float(row["课时"])
                stu_date_h[sname][dshort] += h
                stu_total[sname] += h
                all_stus.add(sname)

            yr_num, mo_num = map(int, sel_month.split("-"))
            _, days_in_month = calendar.monthrange(yr_num, mo_num)
            sorted_date = [f"{mo_num:02d}.{day:02d}" for day in range(1, days_in_month + 1)]
            sorted_stu = sorted(all_stus)

            def display_name(s):
                stat = stu_status_map.get(s, "")
                return format_student_name_with_status(s, stat)
            csv_rows = []
            header_row = ["姓名","年级","总课时"] + sorted_date
            csv_rows.append(header_row)
            for s in sorted_stu:
                row_data = [display_name(s), stu_grade_map.get(s,"未填写"), round(stu_total[s],1)]
                for d in sorted_date:
                    row_data.append(round(stu_date_h[s].get(d,0.0),1))
                csv_rows.append(row_data)
            st.subheader("👁️ 课时矩阵预览")
            preview_matrix = pd.DataFrame(csv_rows[1:], columns=csv_rows[0])
            st.dataframe(preview_matrix, use_container_width=True, hide_index=True, height=380)
            if st.button("生成课时矩阵表格"):
                buf2 = io.StringIO()
                pd.DataFrame(csv_rows).to_csv(buf2, index=False, header=False, encoding="utf-8-sig")
                filename = f"{sel_month}_课时矩阵表_含年级.csv"
                st.download_button(f"📥 下载 {filename}", buf2.getvalue().encode("utf-8-sig"), filename, "text/csv")
                emoji = random.choice(ANIMAL_EMOJIS)
                st.toast(f"{emoji} 课时矩阵表格已生成，请下载", icon="✅")

            st.divider()
            st.subheader("📊 学生各课型档位课时总计")

            stu_label_h = defaultdict(lambda: defaultdict(float))
            stu_tier50_h = defaultdict(float)
            all_labels_set = set()

            for _, row in df_month.iterrows():
                sname = row["姓名"]
                content = str(row.get("学习内容", "")).strip()
                h = safe_float(row.get("课时", 0.0), 0.0)
                label = get_content_tier_label(content)
                stu_label_h[sname][label] += h
                all_labels_set.add(label)
                if get_unit_price(content) == 50:
                    stu_tier50_h[sname] += h

            ordered_labels = [get_content_tier_label(c) for c in LEARN_CONTENTS if get_content_tier_label(c) in all_labels_set]
            for extra_label in sorted(all_labels_set):
                if extra_label not in ordered_labels:
                    ordered_labels.append(extra_label)

            summary_rows = []
            for s in sorted_stu:
                row_dict = {
                    "姓名": display_name(s),
                    "年级": stu_grade_map.get(s, "未填写"),
                }
                for lbl in ordered_labels:
                    row_dict[lbl] = round(stu_label_h[s].get(lbl, 0.0), 1)
                row_dict["50档合计"] = round(stu_tier50_h[s], 1)
                row_dict["本月总课时"] = round(stu_total[s], 1)
                summary_rows.append(row_dict)

            summary_df = pd.DataFrame(summary_rows)
            st.dataframe(summary_df, use_container_width=True, hide_index=True, height=340)

            if not summary_df.empty:
                buf3 = io.StringIO()
                summary_df.to_csv(buf3, index=False, encoding="utf-8-sig")
                sum_filename = f"{sel_month}_各课型档位汇总.csv"
                st.download_button(
                    f"📥 下载 {sum_filename}",
                    buf3.getvalue().encode("utf-8-sig"),
                    sum_filename,
                    "text/csv",
                    key="dl_cat_summary_csv",
                )

# --- 批量导入 ---

elif st.session_state['menu_choice'] == "导入":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📥批量数据导入")
    f = st.file_uploader("上传 CSV", type="csv")
    if f:
        df = pd.read_csv(f)
        bar = st.progress(0)
        if st.button("启动同步"):
            s_now = fetch_feishu_data(TABLE_ID_STUDENTS)
            r_now = fetch_feishu_data(TABLE_ID_RECORDS)
            existing_pairs = set()
            if not r_now.empty and {"姓名", "学习日期"}.issubset(r_now.columns):
                tmp_dt = pd.to_datetime(r_now["学习日期"], unit="ms", errors="coerce").dt.date
                for n_val, d_val in zip(r_now["姓名"], tmp_dt):
                    if pd.notna(n_val) and pd.notna(d_val):
                        existing_pairs.add((str(n_val).strip(), d_val))
            total = len(df)
            for idx, row in df.iterrows():
                name = str(row.get("姓名", "")).strip()
                content = str(row.get("学习内容", "")).strip()
                raw_hour = row.get("课时")
                if pd.isna(raw_hour) or str(raw_hour).strip() == "":
                    hour_val = get_default_hours(content, fallback=0.0)
                else:
                    hour_val = safe_float(raw_hour, 0.0)
                dt_parsed = pd.to_datetime(row.get("学习日期"), errors="coerce")
                if name and content and pd.notna(dt_parsed) and hour_val > 0:
                    d_val = dt_parsed.date()
                    if (name, d_val) not in existing_pairs:
                        ts = int(datetime.datetime.combine(d_val, datetime.time()).timestamp() * 1000)
                        resp = add_feishu_record(TABLE_ID_RECORDS, {"姓名": name, "学习日期": ts, "学习内容": content, "课时": hour_val})
                        if resp.get("code") == 0:
                            adjust_student_remaining_hours(name, -hour_val)
                        existing_pairs.add((name, d_val))
                if total > 0:
                    bar.progress(int((idx + 1) / total * 100))
            st.toast("✅ 批量导入完成", icon="✅")

# --- 单词带背流程 ---

elif st.session_state['menu_choice'] == "wordflow":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📖单词带背流程")
    st.markdown(f"21天抗遗忘复习节点：`{REVIEW_DAYS}`")
```[cite: 2]

主要改动点：
- 新增 `RECORDABLE_STATUSES = ["在读/上课", "代课"]`，让「快速录课」下拉框同时包含代课学员，并做了 `dropna().unique()` 去重和空值保护[cite: 2]。
- 在 `st.form_submit_button` 提交前加了 `if not name:` 拦截，避免 `active_s` 为空时误提交[cite: 2]。