# -*- coding: utf-8 -*-
import streamlit as st
import requests
import pandas as pd
import datetime
import io
import time
import random
import json
from collections import defaultdict

# -------------------------- 1. 核心安全配置 (从 Secrets 读取) --------------------------
APP_ID = st.secrets["FEISHU_APP_ID"]
APP_SECRET = st.secrets["FEISHU_APP_SECRET"]
APP_TOKEN = st.secrets["FEISHU_APP_TOKEN"]
TABLE_ID_STUDENTS = st.secrets["TABLE_ID_STUDENTS"]
TABLE_ID_RECORDS = st.secrets["TABLE_ID_RECORDS"]

# 业务规则配置
REVIEW_DAYS = [1, 2, 3, 5, 7, 9, 12, 14, 17, 21]
LEARN_CONTENTS = ["单词", "大学单词", "雅思单词", "小学阅读", "初中阅读", "初中语法", "高中阅读", "高中完型", "长难句", "雅思", "托福", "四六级"]
WORD_ONLY_CONTENTS = ["单词", "旧数据补录", "导入"]
HOURS_OPTIONS = [float(x) / 2 for x in range(1, 21)]
STATUS_OPTIONS = ["在读/上课", "停课/休假", "结课/毕业", "更换教练"]
GRADE_OPTIONS = ["未填写", "小学", "初一", "初二", "初三", "高一", "高二", "高三", "大学", "成人"]
ANIMAL_EMOJIS = ["🐱", "🐶", "🦊", "🐼", "🐨", "🐯", "🐰", "🦆", "🐸", "🦁"]

TEMPLATE_SYS_KEY = "__SYSTEM_FEEDBACK_TEMPLATES_V2__"

DEFAULT_TEMPLATES = {
    "阅读模板": """阅读课反馈请查收

🌸学员姓名：{姓名}
上课时间: {上课时间}
今日所用课时：{上课课时}小时
实际消课时:{实际消课时}小时
剩余课时:{剩余课时}小时
训练内容:{训练内容}
正确率✅：{正确率}

🌈课堂反馈：
1.训练篇阅读:{阅读篇数}
{课堂反馈}

🔔抗遗忘复习提醒：
文章中挑选的陌生单词一定要按照信封上的抗遗忘时间复习，复习过程中如遇到不熟词汇，不需等待思考，快速复读3-6遍英文和中文，完成抗遗忘动作即可。另外课堂训练中涉及到的词组、相关知识点的笔记，也要按抗遗忘时间去复习。""",

    "单词模板": """叮咚～🔔
您的专属课堂反馈来咯[哇][哇][哇]

姓名:  {姓名}
时间:  {上课时间}

总课时: {总课时}
剩余课时：{剩余课时}
上课老师：{上课老师}

所学教材:
{所学教材}

⭕反馈：
1.单词
👉复习单词{复习单词数}个，检测遗忘单词{复习遗忘数}个
👉新学单词{新学单词数}个，课后检测遗忘{新学遗忘数}个，记得复习哦
👉今日共识记单词{共识记单词数}个

2.课堂表现：
{课堂表现}
❣️不太熟练的单词/词组（因为课程到时而未反复练习的）
{未练词汇}

❣️发音需要注意的单词
{发音注意}

❣️词汇拓展与区分
{词汇拓展}

（1）按照单词表抬头列出的日期以及老师的复习提醒，按时复习单词。
（2）推送纸条时，认识的说一遍英文和中文，遗忘的读3～6遍 ，不需要强求记住，完成这个动作就好[太阳]"""
}

if "menu_choice" not in st.session_state:
    st.session_state["menu_choice"] = "首页"
if "undo_cache" not in st.session_state:
    st.session_state["undo_cache"] = None
if "ai_english_answer" not in st.session_state:
    st.session_state["ai_english_answer"] = ""
if "ai_feedback_answer" not in st.session_state:
    st.session_state["ai_feedback_answer"] = ""
if "feedback_templates" not in st.session_state:
    st.session_state["feedback_templates"] = dict(DEFAULT_TEMPLATES)
if "confirm_del_stu_id" not in st.session_state:
    st.session_state["confirm_del_stu_id"] = None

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
    except Exception:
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
        return {"code": -1}

# ========= 单价逻辑 =========
def get_unit_price(content):
    s = str(content).strip()
    if s in ["初中阅读", "初中语法"]:
        return 45
    if s in ["高中阅读", "高中完型", "长难句", "雅思", "托福", "四六级"]:
        return 50
    if s in ["单词", "大学单词", "雅思单词", "小学阅读", "旧数据补录"]:
        return 40
    return 40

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
    forbidden_undo_keys = ["record_id", "dt_obj", "月份", "日期文字", "小计", "单价", "统计课型", "序号"]
    if origin_fields:
        origin_fields = {k: v for k, v in origin_fields.items() if k not in forbidden_undo_keys}
    if action == "add":
        if not record_id:
            return False, "add操作无record_id"
        res = delete_feishu_record(table_id, record_id)
        if res.get("code") == 0:
            return True, "撤销新增成功，已删除记录"
        else:
            return False, f"删除失败:{res}"
    elif action == "delete":
        if not origin_fields:
            return False, "delete操作缺少原始字段"
        res = add_feishu_record(table_id, origin_fields)
        if res.get("code") == 0:
            return True, "撤销删除成功，已恢复记录"
        else:
            return False, f"恢复新增失败:{res}"
    return False, "未知操作类型"

# ========= 课堂反馈模板读写与生成 =========
def load_templates_from_feishu(s_df):
    if s_df is None or s_df.empty or "姓名" not in s_df.columns:
        return None
    row = s_df[s_df["姓名"] == TEMPLATE_SYS_KEY]
    if not row.empty:
        raw_info = str(row.iloc[0].get("基础信息", "") or "").strip()
        if raw_info:
            try:
                parsed = json.loads(raw_info)
                if isinstance(parsed, dict) and parsed:
                    return parsed
            except Exception:
                pass
    return None

def save_templates_to_feishu(s_df, templates_dict):
    payload_str = json.dumps(templates_dict, ensure_ascii=False)
    if s_df is not None and not s_df.empty and "姓名" in s_df.columns:
        row = s_df[s_df["姓名"] == TEMPLATE_SYS_KEY]
        if not row.empty:
            rid = row.iloc[0]["record_id"]
            return update_feishu_record(TABLE_ID_STUDENTS, rid, {"基础信息": payload_str})
    return add_feishu_record(TABLE_ID_STUDENTS, {
        "姓名": TEMPLATE_SYS_KEY,
        "状态": "结课/毕业",
        "年级": "未填写",
        "剩余课时": 0.0,
        "基础信息": payload_str
    })

def format_hour_text(val):
    try:
        num = float(val)
        s = f"{num:.2f}".rstrip("0").rstrip(".")
        return f"{s}h"
    except Exception:
        return str(val)

def render_custom_template(tpl_text, context_map):
    output = str(tpl_text)
    for k, v in context_map.items():
        output = output.replace(f"{{{k}}}", str(v))
    return output

def sync_student_remain_hours(s_df_all, student_name, mode, target_remain_h, deduct_class_h):
    if s_df_all is None or s_df_all.empty or "姓名" not in s_df_all.columns:
        return False, "未获取到学生档案数据", None

    matched = s_df_all[s_df_all["姓名"] == student_name]
    if matched.empty:
        return False, f"未找到学生【{student_name}】的档案记录", None

    row = matched.iloc[0]
    record_id = row.get("record_id")
    if not record_id:
        return False, f"学生【{student_name}】缺少 record_id，无法更新", None

    current_rem = float(row.get("剩余课时", 0) or 0)
    if mode == "use_input":
        final_rem = max(0.0, round(float(target_remain_h), 2))
        action_desc = f"按填写值更新为 {final_rem:g}h"
    elif mode == "deduct_class":
        final_rem = max(0.0, round(current_rem - float(deduct_class_h), 2))
        action_desc = f"扣除 {float(deduct_class_h):g}h（原 {current_rem:g}h → 现 {final_rem:g}h）"
    else:
        return False, "未知的课时同步模式", None

    resp = update_feishu_record(TABLE_ID_STUDENTS, record_id, {"剩余课时": final_rem})
    if resp.get("code") == 0:
        return True, f"已同步【{student_name}】剩余课时：{action_desc}", final_rem
    return False, f"飞书更新失败：{resp.get('msg', '未知错误')}", None

# ========= 免费英语教学 AI 接口调用 =========
def call_english_teaching_ai(system_prompt, user_prompt):
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    endpoints = []
    try:
        custom_key = st.secrets.get("AI_API_KEY", "")
        custom_url = st.secrets.get("AI_BASE_URL", "")
        custom_model = st.secrets.get("AI_MODEL", "glm-4-flash")
        if custom_key and custom_url:
            endpoints.append({
                "name": "Secrets自定义接口",
                "url": custom_url,
                "model": custom_model,
                "key": custom_key,
            })
    except Exception:
        pass

    endpoints.extend([
        {
            "name": "Kilo Free Gateway",
            "url": "https://api.kilo.ai/api/gateway/chat/completions",
            "model": "kilo-auto/free",
            "key": "",
        },
        {
            "name": "LLM7 Free API",
            "url": "https://api.llm7.io/v1/chat/completions",
            "model": "gpt-3.5-turbo",
            "key": "",
        },
    ])

    errors = []
    for ep in endpoints:
        headers = {"Content-Type": "application/json"}
        if ep["key"]:
            headers["Authorization"] = f"Bearer {ep['key']}"
        payload = {
            "model": ep["model"],
            "messages": messages,
            "temperature": 0.7,
        }
        try:
            resp = requests.post(ep["url"], headers=headers, json=payload, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices", [])
                if choices and choices[0].get("message", {}).get("content"):
                    return True, choices[0]["message"]["content"].strip(), ep["name"]
                errors.append(f"{ep['name']}: 返回格式异常")
            else:
                errors.append(f"{ep['name']} (HTTP {resp.status_code})")
        except Exception as e:
            errors.append(f"{ep['name']}: {str(e)}")

    return False, "免费AI通道暂时繁忙，请稍后再试。\n详情：" + "；".join(errors), None

# -------------------------- 3. 全局页面样式 --------------------------
st.set_page_config(page_title="FishTeacher", layout="wide", page_icon="🐟")
st.markdown("""
<style>
.block-container {
    max-width: 1400px !important;
    padding-top: 1rem !important;
    padding-left:2rem;
    padding-right:2rem;
}
@media (max-width: 768px) {
    [data-testid="column"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }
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
.brand-title {
    font-size: 32px;
    font-weight: bold;
    text-align: center;
    margin-bottom: 10px;
}
.brand-desc {
    font-size: 10px;
    color:#666666;
    text-align: center;
    margin-bottom: 15px;
}
footer {visibility: hidden;}
div[data-testid="stDataFrame"] {
    background-color: #ffffff !important;
}
div[data-testid="stDataFrame"] table {
    background-color: #ffffff !important;
}
div[data-testid="stDataFrame"] th {
    background-color: #f7f9fc !important;
    color: #000000 !important;
}
div[data-testid="stDataFrame"] td {
    background-color: #ffffff !important;
    color: #000000 !important;
}
</style>
""", unsafe_allow_html=True)

st.markdown('<p class="brand-title">🐟 FishTeacher</p>', unsafe_allow_html=True)
st.markdown('<p class="brand-desc">掌上拇指便捷管理</p>', unsafe_allow_html=True)

def back_home():
    st.session_state["menu_choice"] = "首页"
    st.rerun()

# --- 首页菜单 ---
if st.session_state["menu_choice"] == "首页":
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🔍 复习提醒"): st.session_state["menu_choice"] = "提醒"; st.rerun()
        if st.button("📊 账目&明细"): st.session_state["menu_choice"] = "account"; st.rerun()
        if st.button("👥 学生档案"): st.session_state["menu_choice"] = "名册"; st.rerun()
        if st.button("🗣️ 课堂英语话术"): st.session_state["menu_choice"] = "english_talk"; st.rerun()
    with col2:
        if st.button("📝 快速录课"): st.session_state["menu_choice"] = "录入"; st.rerun()
        if st.button("📄 导出21天"): st.session_state["menu_choice"] = "导出"; st.rerun()
        if st.button("📥 批量数据导入"): st.session_state["menu_choice"] = "导入"; st.rerun()
        if st.button("📖单词带背流程"): st.session_state["menu_choice"] = "wordflow"; st.rerun()

# --- 复习提醒模块 ---
elif st.session_state["menu_choice"] == "提醒":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("🔍复习提醒")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if not r_df.empty:
        r_df["dt"] = pd.to_datetime(r_df["学习日期"], unit="ms", errors="coerce").dt.date
        q_date = st.date_input("选择提醒日期", datetime.date.today())
        target_s = st.selectbox("指定学员", ["全部学生"] + sorted(r_df["姓名"].dropna().unique().tolist()))
        reminders = {}
        for _, row in r_df.iterrows():
            if row.get("学习内容") in WORD_ONLY_CONTENTS and pd.notna(row.get("dt")):
                diff = (q_date - row["dt"]).days + 1
                if diff in REVIEW_DAYS:
                    n = row["姓名"]
                    if target_s != "全部学生" and n != target_s:
                        continue
                    if n not in reminders:
                        reminders[n] = []
                    reminders[n].append(row["dt"].strftime("%Y-%m-%d"))
        if reminders:
            for name, dates in reminders.items():
                with st.container(border=True):
                    st.markdown(f"👤 **{name}**")
                    st.code(generate_wechat_msg(name, q_date, dates), language=None)
        else:
            st.info("今日该学生无复习任务")

# --- 账目&明细 ---
elif st.session_state["menu_choice"] == "account":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📊账目&明细")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df.empty:
        st.info("暂无上课记录")
    else:
        r_df["dt_obj"] = pd.to_datetime(r_df["学习日期"], unit="ms", errors="coerce")
        r_df["月份"] = r_df["dt_obj"].dt.strftime("%Y-%m")
        r_df["日期文字"] = r_df["dt_obj"].dt.strftime("%Y-%m-%d")
        target_m = st.selectbox("📅 选择月份", sorted(r_df["月份"].dropna().unique(), reverse=True))
        m_df = r_df[r_df["月份"] == target_m].copy()
        m_df["单价"] = m_df["学习内容"].apply(get_unit_price)
        m_df["课时"] = pd.to_numeric(m_df["课时"], errors="coerce").fillna(0)
        m_df["小计"] = m_df["课时"] * m_df["单价"]

        col_metric_1, col_metric_2 = st.columns(2)
        with col_metric_1:
            st.metric("💰 本月总薪资", f"¥{m_df['小计'].sum():,.0f}")
        with col_metric_2:
            st.metric("⌛ 本月总课时", f"{m_df['课时'].sum():.1f} h")

        st.markdown("**📊 按单价合并统计**")
        price_group = m_df.groupby("单价").agg(
            总课时=("课时", "sum"),
            总金额=("小计", "sum"),
            包含课型=("学习内容", lambda x: "、".join(sorted(set(x.dropna().tolist()))))
        ).reset_index()
        price_group = price_group.sort_values("单价", ascending=False)
        price_group = price_group[["单价", "包含课型", "总课时", "总金额"]]
        st.dataframe(price_group, use_container_width=True, hide_index=True)

        st.divider()
        col_stat, col_log = st.columns([5, 5])
        with col_stat:
            st.subheader("📋 学生月度统计")
            def merge_course_name(c):
                if c in ["单词", "旧数据补录", "大学单词", "雅思单词"]:
                    return "单词课(合并)"
                return c
            m_df["统计课型"] = m_df["学习内容"].apply(merge_course_name)
            sum_df = m_df.groupby(["姓名", "统计课型"]).agg({"课时": "sum", "小计": "sum"}).reset_index()
            stu_total = m_df.groupby("姓名").agg({"课时": "sum", "小计": "sum"}).reset_index()
            final_df = pd.merge(stu_total, sum_df[["姓名", "统计课型", "课时", "小计"]], on="姓名", how="left")
            final_df.insert(0, "序号", range(1, len(final_df) + 1))
            st.dataframe(final_df, use_container_width=True, hide_index=True, height=340)

            st.markdown("---")
            sel_stu = st.selectbox("🔍 选择学生查看当月明细", ["请选择"] + sorted(m_df["姓名"].dropna().unique()))
            if sel_stu != "请选择":
                detail_df = m_df[m_df["姓名"] == sel_stu].sort_values("日期文字", ascending=False)
                st.dataframe(detail_df[["日期文字", "学习内容", "课时", "单价", "小计"]], use_container_width=True, hide_index=True)
        with col_log:
            st.subheader("📜 全部流水记录")
            st.dataframe(m_df[["姓名", "日期文字", "学习内容", "课时", "单价", "小计"]], use_container_width=True, hide_index=True, height=400)
            st.divider()
            tab_del, tab_edit = st.tabs(["🗑 删除上课记录", "✏ 修改上课记录(日期/内容/课时)"])
            with tab_del:
                del_row = None
                del_sel_stu = st.selectbox("1.选择学生", ["请选择"] + sorted(m_df["姓名"].dropna().unique()), key="del_acc_stu")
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
                            "action": "delete",
                            "table_id": TABLE_ID_RECORDS,
                            "record_id": del_row["record_id"],
                            "origin_fields": del_row.to_dict()
                        }
                        delete_feishu_record(TABLE_ID_RECORDS, del_row["record_id"])
                        st.toast("🗑 记录已删除，下方支持撤销", icon="⚠️")
                        time.sleep(1)
                        st.rerun()
            with tab_edit:
                edit_target = None
                edit_sel_stu = st.selectbox("1.选择学生", ["请选择"] + sorted(m_df["姓名"].dropna().unique()), key="edit_acc_stu")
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
                            all_rec["parse_dt"] = pd.to_datetime(all_rec["学习日期"], unit="ms", errors="coerce").dt.date
                            cond = (all_rec["姓名"] == edit_sel_stu) & (all_rec["parse_dt"] == new_d) & (all_rec["record_id"] != edit_target["record_id"])
                            if all_rec[cond].shape[0] > 0:
                                dup = True
                        if dup:
                            st.toast(f"⚠️ {edit_sel_stu}该日期已有课程，不可重复", icon="⚠️")
                        else:
                            ts = int(datetime.datetime.combine(new_d, datetime.time()).timestamp() * 1000)
                            update_feishu_record(TABLE_ID_RECORDS, edit_target["record_id"], {"学习日期": ts, "学习内容": new_c, "课时": new_h})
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

# --- 快速录课 ---
elif st.session_state["menu_choice"] == "录入":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📝快速录课")
    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    active_s = sorted(s_df[(s_df["状态"] == "在读/上课") & (s_df["姓名"] != TEMPLATE_SYS_KEY)]["姓名"].tolist()) if not s_df.empty else []
    st.subheader("📝 新增录课")
    with st.form("in"):
        name = st.selectbox("学生姓名", active_s)
        date = st.date_input("上课日期")
        content = st.selectbox("内容", LEARN_CONTENTS)
        hour = st.selectbox("课时", HOURS_OPTIONS, index=1)
        submit = st.form_submit_button("确认录入")
        if submit and name:
            real_time_record_df = fetch_feishu_data(TABLE_ID_RECORDS)
            duplicate = False
            if not real_time_record_df.empty:
                real_time_record_df["parse_date"] = pd.to_datetime(real_time_record_df["学习日期"], unit="ms", errors="coerce").dt.date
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
                    new_remain = 0.0
                    stu_row = s_df[s_df["姓名"] == name]
                    if not stu_row.empty:
                        s_record_id = stu_row.iloc[0]["record_id"]
                        current_remain = float(stu_row.iloc[0].get("剩余课时", 0) or 0)
                        new_remain = max(0.0, current_remain - float(hour))
                        update_feishu_record(TABLE_ID_STUDENTS, s_record_id, {"剩余课时": new_remain})

                    emoji = random.choice(ANIMAL_EMOJIS)
                    st.toast(f"{emoji} 同步成功！已自动扣除 {name} 课时 {hour}h (剩余: {new_remain}h)", icon="✅")
                    time.sleep(1.2); st.rerun()

    st.divider()
    st.subheader("✏️ 修改上课记录")
    r_df_edit = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df_edit.empty:
        st.info("暂无上课记录")
    else:
        r_df_edit["dt_obj"] = pd.to_datetime(r_df_edit["学习日期"], unit="ms", errors="coerce")
        r_df_edit["日期文字"] = r_df_edit["dt_obj"].dt.strftime("%Y-%m-%d")
        edit_target = None
        e_stu = st.selectbox("1.选择学生", ["请选择学生"] + sorted(r_df_edit["姓名"].dropna().unique().tolist()), key="edit_in_stu")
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
            idx_c = LEARN_CONTENTS.index(old_content) if (old_content := old_c) in LEARN_CONTENTS else 0
            idx_h = HOURS_OPTIONS.index(old_h) if old_h in HOURS_OPTIONS else 1
            new_d = st.date_input("修改上课日期", value=old_d, key="edit_in_newdate")
            new_c = st.selectbox("修改学习内容", LEARN_CONTENTS, index=idx_c, key="edit_in_content")
            new_h = st.selectbox("修改课时时长", HOURS_OPTIONS, index=idx_h, key="edit_in_hour")
            if st.button("💾 保存修改", key="btn_save_edit_in"):
                ts = int(datetime.datetime.combine(new_d, datetime.time()).timestamp() * 1000)
                update_fields = {"学习日期": ts, "学习内容": new_c, "课时": new_h}
                resp = update_feishu_record(TABLE_ID_RECORDS, edit_target["record_id"], update_fields)
                if resp.get("code") == 0:
                    diff_h = new_h - old_h
                    if diff_h != 0 and not s_df.empty:
                        s_row = s_df[s_df["姓名"] == e_stu]
                        if not s_row.empty:
                            s_rid = s_row.iloc[0]["record_id"]
                            cur_rem = float(s_row.iloc[0].get("剩余课时", 0) or 0)
                            update_feishu_record(TABLE_ID_STUDENTS, s_rid, {"剩余课时": max(0.0, cur_rem - diff_h)})
                    emoji = random.choice(ANIMAL_EMOJIS)
                    st.toast(f"{emoji} 修改成功！课时已联动更新", icon="✅")
                    time.sleep(1); st.rerun()
                else:
                    st.toast("❌ 修改失败", icon="❌")

# --- 学生档案 (多模板管理 + 反馈生成 + 勾选同步飞书剩余课时 + 档案课时管理) ---
elif st.session_state["menu_choice"] == "名册":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("👥 学生档案 & 课时管理")

    s_df_raw = fetch_feishu_data(TABLE_ID_STUDENTS)
    r_df_all = fetch_feishu_data(TABLE_ID_RECORDS)

    cloud_tpls = load_templates_from_feishu(s_df_raw)
    if cloud_tpls and not st.session_state.get("tpl_v2_loaded"):
        merged = dict(DEFAULT_TEMPLATES)
        merged.update(cloud_tpls)
        st.session_state["feedback_templates"] = merged
        st.session_state["tpl_v2_loaded"] = True

    if not s_df_raw.empty and "姓名" in s_df_raw.columns:
        s_df = s_df_raw[s_df_raw["姓名"] != TEMPLATE_SYS_KEY].copy()
    else:
        s_df = s_df_raw

    # ==================== 1. 输入并保存模板（支持单词/阅读/后续新增长难句等） ====================
    with st.expander("🧩 课堂反馈模板库（编辑保存 / 新增长难句等模板）", expanded=False):
        tpl_names = list(st.session_state["feedback_templates"].keys())
        col_m1, col_m2 = st.columns([2, 1])
        with col_m1:
            manage_tpl_name = st.selectbox("选择要编辑的模板", tpl_names, key="manage_tpl_select")
        with col_m2:
            new_tpl_name = st.text_input("或输入新模板名称（如：长难句模板）", placeholder="例如：长难句模板", key="new_tpl_name_input")

        current_edit_body = st.session_state["feedback_templates"].get(manage_tpl_name, "")
        tpl_body_input = st.text_area(
            "模板内容（使用 `{字段名}` 作为占位符，例如 `{姓名}`、`{上课时间}`、`{上课课时}`、`{剩余课时}`）",
            value=current_edit_body,
            height=260,
            key="tpl_body_editor"
        )

        b1, b2, b3 = st.columns(3)
        if b1.button("💾 保存当前模板", key="btn_save_curr_tpl"):
            target_key = new_tpl_name.strip() if new_tpl_name.strip() else manage_tpl_name
            if tpl_body_input.strip():
                st.session_state["feedback_templates"][target_key] = tpl_body_input
                resp = save_templates_to_feishu(s_df_raw, st.session_state["feedback_templates"])
                st.session_state["tpl_v2_loaded"] = True
                if resp.get("code") == 0:
                    st.toast(f"✅ 模板【{target_key}】已保存至云端", icon="✅")
                else:
                    st.toast(f"⚠️ 【{target_key}】已在当前会话保存", icon="⚠️")
                time.sleep(0.5)
                st.rerun()
            else:
                st.toast("⚠️ 模板内容不能为空", icon="⚠️")

        if b2.button("➕ 新增为独立模板", key="btn_add_new_tpl"):
            clean_new = new_tpl_name.strip()
            if not clean_new:
                st.toast("⚠️ 请先在右侧输入新模板名称（如：长难句模板）", icon="⚠️")
            elif not tpl_body_input.strip():
                st.toast("⚠️ 请输入模板内容", icon="⚠️")
            else:
                st.session_state["feedback_templates"][clean_new] = tpl_body_input
                save_templates_to_feishu(s_df_raw, st.session_state["feedback_templates"])
                st.session_state["tpl_v2_loaded"] = True
                st.toast(f"✅ 已新增模板【{clean_new}】", icon="✅")
                time.sleep(0.5)
                st.rerun()

        if b3.button("♻️ 恢复默认阅读/单词模板", key="btn_restore_default_tpls"):
            st.session_state["feedback_templates"].update(DEFAULT_TEMPLATES)
            save_templates_to_feishu(s_df_raw, st.session_state["feedback_templates"])
            st.session_state["tpl_v2_loaded"] = True
            st.toast("✅ 已恢复默认阅读与单词模板", icon="✅")
            time.sleep(0.5)
            st.rerun()

    # ==================== 2. 添加新学员 ====================
    with st.expander("➕ 添加新学员（支持初始剩余课时）", expanded=False):
        with st.form("add_stu_form"):
            n = st.text_input("姓名")
            grade = st.selectbox("年级", GRADE_OPTIONS)
            s_status = st.selectbox("状态", STATUS_OPTIONS)
            init_hours = st.number_input("初始总剩余课时 (h)", min_value=0.0, max_value=200.0, value=0.0, step=0.5)
            info = st.text_area("基础档案信息")
            if st.form_submit_button("确认入库"):
                if n:
                    if not s_df.empty and n in s_df["姓名"].tolist():
                        st.toast(f"⚠️ 学生【{n}】档案已存在！", icon="⚠️")
                    else:
                        new_stu_fields = {"姓名": n, "年级": grade, "状态": s_status, "剩余课时": init_hours, "基础信息": info}
                        resp = add_feishu_record(TABLE_ID_STUDENTS, new_stu_fields)
                        record_id = resp.get("data", {}).get("record_id")
                        st.session_state["undo_cache"] = {
                            "action": "add", "table_id": TABLE_ID_STUDENTS,
                            "record_id": record_id, "origin_fields": new_stu_fields
                        }
                        emoji = random.choice(ANIMAL_EMOJIS)
                        st.toast(f"{emoji} 学员入库成功！初始课时：{init_hours}h", icon="✅")
                        time.sleep(1); st.rerun()

    # ==================== 3. 选择学生 -> 生成课堂反馈 + 同步飞书剩余课时 + 编辑档案 ====================
    if not s_df.empty:
        st.divider()
        st.subheader("✉️ 生成学生课堂反馈")

        stu_list = sorted(s_df["姓名"].dropna().unique().tolist())
        tpl_list = list(st.session_state["feedback_templates"].keys())

        c_top1, c_top2 = st.columns(2)
        with c_top1:
            selected_stu = st.selectbox("1. 选择学生姓名", stu_list, key="fb_stu_select")
        with c_top2:
            selected_tpl_name = st.selectbox("2. 选择反馈模板", tpl_list, key="fb_tpl_select")

        stu_row = s_df[s_df["姓名"] == selected_stu].iloc[0]
        default_rem_h = float(stu_row.get("剩余课时", 0) or 0)

        default_time_str = f"{datetime.date.today().strftime('%m月%d日')} 18:00-19:00"
        default_class_h = 1.0
        if not r_df_all.empty and "姓名" in r_df_all.columns:
            sub_r = r_df_all[r_df_all["姓名"] == selected_stu].copy()
            if not sub_r.empty and "学习日期" in sub_r.columns:
                sub_r["_dt"] = pd.to_datetime(sub_r["学习日期"], unit="ms", errors="coerce")
                sub_r = sub_r.sort_values("_dt", ascending=False)
                top_r = sub_r.iloc[0]
                if pd.notna(top_r["_dt"]):
                    default_time_str = f"{top_r['_dt'].strftime('%m月%d日')} 18:00-19:00"
                try:
                    default_class_h = float(top_r.get("课时", 1.0) or 1.0)
                except Exception:
                    default_class_h = 1.0

        rem_input_key = f"fb_remain_hours_{selected_stu}"
        rem_override_key = f"fb_remain_override_{selected_stu}"

        # 在 number_input 实例化之前同步覆盖值，避免 StreamlitWidgetAlreadyInstantiatedError
        if rem_override_key in st.session_state:
            st.session_state[rem_input_key] = float(st.session_state.pop(rem_override_key))
        elif rem_input_key not in st.session_state:
            st.session_state[rem_input_key] = float(default_rem_h)

        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            class_time_str = st.text_input("上课时间", value=default_time_str, key=f"fb_class_time_{selected_stu}")
        with f_col2:
            class_hours = st.number_input("上课课时 (小时)", min_value=0.0, max_value=20.0, value=default_class_h, step=0.5, key=f"fb_class_hours_{selected_stu}")
        with f_col3:
            remain_hours = st.number_input("剩余课时 (小时)", min_value=0.0, max_value=500.0, step=0.5, key=rem_input_key)

        extra_ctx = {
            "姓名": selected_stu,
            "上课时间": class_time_str,
            "上课课时": f"{class_hours:g}",
            "实际消课时": f"{class_hours:g}",
            "剩余课时": f"{remain_hours:g}",
            "总课时": format_hour_text(default_rem_h + class_hours),
            "上课老师": "王老师",
            "所学教材": "小学考纲 finished\n初中考纲 finished\n必修一 finished\n必修二  finished\n必修三 learning",
            "训练内容": "初中中级阅读",
            "正确率": "85%",
            "阅读篇数": "2篇",
            "课堂反馈": "整体来说，词汇基础不错，阅读技巧还需多练习，细节题和猜词题注意定位句与同义改写，主旨题注意选项对比。",
            "复习单词数": "100",
            "复习遗忘数": "34",
            "新学单词数": "20",
            "新学遗忘数": "0",
            "共识记单词数": "54",
            "课堂表现": "课堂专注度较高，课下需保持按时复习节奏。",
            "未练词汇": "0",
            "发音注意": "0",
            "词汇拓展": "# eager\n英 /ˈiːɡə(r)/  美 /ˈiːɡər/\n✅ 核心释义：热切的；渴望的\n✅ 高频搭配：be eager to do sth 渴望做某事",
        }

        if "阅读" in selected_tpl_name:
            with st.expander("✏️ 补充阅读课细节字段", expanded=True):
                r_c1, r_c2 = st.columns(2)
                extra_ctx["训练内容"] = r_c1.text_input("训练内容", value=extra_ctx["训练内容"], key="fb_rd_content")
                extra_ctx["正确率"] = r_c2.text_input("正确率", value=extra_ctx["正确率"], key="fb_rd_acc")
                extra_ctx["阅读篇数"] = st.text_input("训练篇数", value=extra_ctx["阅读篇数"], key="fb_rd_count")
                extra_ctx["课堂反馈"] = st.text_area("课堂反馈正文", value=extra_ctx["课堂反馈"], height=100, key="fb_rd_body")
        elif "单词" in selected_tpl_name:
            with st.expander("✏️ 补充单词课细节字段", expanded=True):
                w_c1, w_c2, w_c3 = st.columns(3)
                extra_ctx["复习单词数"] = w_c1.text_input("复习单词数", value=extra_ctx["复习单词数"], key="fb_wd_rev")
                extra_ctx["复习遗忘数"] = w_c2.text_input("复习遗忘数", value=extra_ctx["复习遗忘数"], key="fb_wd_rev_f")
                extra_ctx["共识记单词数"] = w_c3.text_input("今日共识记单词数", value=extra_ctx["共识记单词数"], key="fb_wd_all")
                w_c4, w_c5 = st.columns(2)
                extra_ctx["新学单词数"] = w_c4.text_input("新学单词数", value=extra_ctx["新学单词数"], key="fb_wd_new")
                extra_ctx["新学遗忘数"] = w_c5.text_input("新学遗忘数", value=extra_ctx["新学遗忘数"], key="fb_wd_new_f")
                extra_ctx["上课老师"] = st.text_input("上课老师", value=extra_ctx["上课老师"], key="fb_wd_teacher")
                extra_ctx["所学教材"] = st.text_area("所学教材", value=extra_ctx["所学教材"], height=100, key="fb_wd_books")
                extra_ctx["课堂表现"] = st.text_area("课堂表现", value=extra_ctx["课堂表现"], height=80, key="fb_wd_perf")
                extra_ctx["词汇拓展"] = st.text_area("词汇拓展与区分", value=extra_ctx["词汇拓展"], height=140, key="fb_wd_ext")
        else:
            with st.expander("✏️ 补充自定义模板内容", expanded=True):
                extra_ctx["课堂反馈"] = st.text_area("核心反馈 / 长难句解析内容", value=extra_ctx["课堂反馈"], height=120, key="fb_custom_body")

        chosen_tpl_text = st.session_state["feedback_templates"].get(selected_tpl_name, "")
        final_feedback_text = render_custom_template(chosen_tpl_text, extra_ctx)

        st.markdown("#### 📋 生成结果（点击代码块右上角可直接复制）")
        st.code(final_feedback_text, language=None)

        # 勾选同步更新剩余课时至飞书学生档案
        with st.container(border=True):
            sync_enabled = st.checkbox(
                "☑️ 同步更新该生剩余课时至飞书学生档案",
                value=False,
                key=f"chk_sync_hours_{selected_stu}"
            )
            if sync_enabled:
                sync_mode_label = st.radio(
                    "选择同步方式",
                    options=[
                        f"使用上方填写的“剩余课时”（当前填写：{remain_hours:g}h）",
                        f"按“上课课时”扣除（当前档案：{default_rem_h:g}h，扣除：{class_hours:g}h → 剩余：{max(0.0, round(default_rem_h - class_hours, 2)):g}h）"
                    ],
                    key=f"radio_sync_mode_{selected_stu}"
                )
                chosen_mode = "use_input" if sync_mode_label.startswith("使用上方填写") else "deduct_class"

                if st.button("🔄 确认同步剩余课时到飞书", key=f"btn_sync_hours_{selected_stu}"):
                    ok, msg, updated_h = sync_student_remain_hours(
                        s_df_raw,
                        student_name=selected_stu,
                        mode=chosen_mode,
                        target_remain_h=remain_hours,
                        deduct_class_h=class_hours,
                    )
                    emoji = random.choice(ANIMAL_EMOJIS)
                    if ok:
                        st.session_state[rem_override_key] = float(updated_h)
                        st.toast(f"{emoji} {msg}", icon="✅")
                        time.sleep(0.8)
                        st.rerun()
                    else:
                        st.toast(f"❌ {msg}", icon="❌")

        st.divider()
        st.subheader("📂 编辑/查看学生档案 & 课时充值扣除")
        ts = st.selectbox("选择学生姓名", ["未选择"] + stu_list, index=stu_list.index(selected_stu) + 1, key="select_stu_profile")
        if ts != "未选择":
            data = s_df[s_df["姓名"] == ts].iloc[0]
            with st.container(border=True):
                current_grade = data.get("年级", "未填写")
                idx_g = GRADE_OPTIONS.index(current_grade) if current_grade in GRADE_OPTIONS else 0

                col_info1, col_info2 = st.columns(2)
                with col_info1:
                    ng = st.selectbox("年级", GRADE_OPTIONS, index=idx_g, key="edit_stu_grade")
                    ns = st.selectbox("状态", STATUS_OPTIONS, index=STATUS_OPTIONS.index(data["状态"]) if data["状态"] in STATUS_OPTIONS else 0, key="edit_stu_status")
                with col_info2:
                    current_rem = float(data.get("剩余课时", 0) or 0)
                    st.metric("⏳ 当前剩余课时", f"{current_rem:.1f} h")
                    adjust_h = st.number_input("快捷充值(+) / 手动扣除(-) 课时", min_value=-50.0, max_value=50.0, value=0.0, step=0.5, key="adjust_hours_num")

                ni = st.text_area("基础档案信息 / 备注", value=data.get("基础信息", ""), height=150, key="edit_stu_info")

                c1, c2 = st.columns(2)
                if c1.button("💾 保存档案内容及课时调整"):
                    final_rem = max(0.0, round(current_rem + adjust_h, 2))
                    update_feishu_record(TABLE_ID_STUDENTS, data["record_id"], {
                        "年级": ng,
                        "状态": ns,
                        "剩余课时": final_rem,
                        "基础信息": ni
                    })
                    st.session_state[f"fb_remain_override_{ts}"] = float(final_rem)
                    emoji = random.choice(ANIMAL_EMOJIS)
                    st.toast(f"{emoji} 档案已更新！当前剩余课时：{final_rem}h", icon="✅")
                    time.sleep(1); st.rerun()
                if c2.button("🗑️ 彻底删除该学生档案"):
                    st.session_state["confirm_del_stu_id"] = data["record_id"]

                if st.session_state.get("confirm_del_stu_id") == data["record_id"]:
                    st.warning(f"⚠️ 确定要彻底删除学员【{ts}】吗？")
                    if st.button("✅ 确认彻底删除", key="btn_real_del_stu"):
                        st.session_state["undo_cache"] = {
                            "action": "delete", "table_id": TABLE_ID_STUDENTS,
                            "record_id": data["record_id"], "origin_fields": data.to_dict()
                        }
                        delete_feishu_record(TABLE_ID_STUDENTS, data["record_id"])
                        st.session_state["confirm_del_stu_id"] = None
                        st.toast("⚠️ 学员已删除", icon="⚠️")
                        time.sleep(1); st.rerun()

            st.markdown(f"#### 📜 {ts} 的上课及扣课流水明细")
            if not r_df_all.empty and "姓名" in r_df_all.columns:
                stu_records = r_df_all[r_df_all["姓名"] == ts].copy()
                if not stu_records.empty:
                    stu_records["dt_obj"] = pd.to_datetime(stu_records["学习日期"], unit="ms", errors="coerce")
                    stu_records["上课日期"] = stu_records["dt_obj"].dt.strftime("%Y-%m-%d")
                    stu_records = stu_records.sort_values("上课日期", ascending=False)
                    st.dataframe(stu_records[["上课日期", "学习内容", "课时"]], use_container_width=True, hide_index=True)
                else:
                    st.info("该学员暂无上课打卡记录")

    st.divider()
    st.subheader("↩️ 撤销上一步操作")
    cache_exist = isinstance(st.session_state.get("undo_cache"), dict)
    if cache_exist:
        st.success(f"✅ 当前可撤销：{st.session_state['undo_cache']['action']}")
    else:
        st.warning("⚠️ 暂无待撤销操作")
    chk_undo_enable = st.checkbox("启用撤销操作", disabled=not cache_exist, key="chk_undo_enable_stu")
    chk_undo_confirm = st.checkbox("确认执行撤销", disabled=not chk_undo_enable, key="chk_undo_confirm_stu")
    if st.button("✅ 执行撤销", disabled=not (chk_undo_enable and chk_undo_confirm)):
        ok, msg = execute_undo()
        if ok:
            st.toast(f"✅{msg}", icon="✅")
        else:
            st.toast(f"❌{msg}", icon="❌")
        st.session_state["undo_cache"] = None
        time.sleep(0.8); st.rerun()

# --- 导出21天表 + 本月课时表格 ---
elif st.session_state["menu_choice"] == "导出":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📄导出功能")
    r_all = fetch_feishu_data(TABLE_ID_RECORDS)
    stu_df_all = fetch_feishu_data(TABLE_ID_STUDENTS)
    if not stu_df_all.empty and "姓名" in stu_df_all.columns:
        stu_df_all = stu_df_all[stu_df_all["姓名"] != TEMPLATE_SYS_KEY]
    if r_all.empty:
        st.info("暂无上课记录，无法导出")
    else:
        r_all["dt"] = pd.to_datetime(r_all["学习日期"], unit="ms", errors="coerce").dt.date
        r_all["ym_str"] = r_all["dt"].apply(lambda x: x.strftime("%Y-%m") if pd.notna(x) else None)
        tab1, tab2 = st.tabs(["📄 导出21天抗遗忘表", "📊 导出本月课时表格(行学生，列日期)"])
        with tab1:
            target = st.selectbox("学员", sorted(r_all["姓名"].dropna().unique().tolist()))
            sub = r_all[r_all["姓名"] == target].sort_values("dt")
            output = [["21天表", "", ""], [f"姓名：{target}", "", ""], ["日期", "复习", "新学", "第1天", "第2天", "第3天", "第5天", "第7天", "第9天", "第12天", "第14天", "第17天", "第21天"]]
            for _, row in sub.iterrows():
                ld = row["dt"]
                if pd.notna(ld):
                    rvs = [(ld + datetime.timedelta(days=d - 1)).strftime("%Y/%m/%d") for d in REVIEW_DAYS]
                    output.append([ld.strftime("%Y/%m/%d"), "", ""] + rvs)
            preview_df = pd.DataFrame(output[2:])
            st.subheader("👁️ 表格预览")
            st.dataframe(preview_df, use_container_width=True, hide_index=True, height=350)
            if st.button("生成21天表格"):
                buf = io.StringIO()
                pd.DataFrame(output).to_csv(buf, index=False, header=False, encoding="utf-8-sig")
                st.download_button(f"📥 下载 {target}_21天表.csv", buf.getvalue().encode("utf-8-sig"), f"{target}_21天表.csv", "text/csv")
        with tab2:
            months = sorted(r_all["ym_str"].dropna().unique().tolist(), reverse=True)
            if months:
                sel_ym = st.selectbox("选择导出月份", months, key="export_ym_select")
                m_sub = r_all[r_all["ym_str"] == sel_ym].copy()
                m_sub["day_str"] = m_sub["dt"].apply(lambda d: d.strftime("%m-%d") if pd.notna(d) else "")
                pivot_df = m_sub.pivot_table(index="姓名", columns="day_str", values="课时", aggfunc="sum", fill_value=0)
                st.dataframe(pivot_df, use_container_width=True)
                csv_buf = io.StringIO()
                pivot_df.to_csv(csv_buf, encoding="utf-8-sig")
                st.download_button(f"📥 下载 {sel_ym}_本月课时表.csv", csv_buf.getvalue().encode("utf-8-sig"), f"{sel_ym}_本月课时表.csv", "text/csv")

# --- 占位分支页面 ---
else:
    if st.button("🏠 返回主菜单"): back_home()
    st.info("该功能模块正在完善中，可点击上方按钮返回主菜单。")
