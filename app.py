# -*- coding: utf-8 -*-

import streamlit as st
import requests
import pandas as pd
import datetime
import random
import json

# -------------------------- 1. 核心安全配置 (从 Secrets 读取) --------------------------

APP_ID = st.secrets["FEISHU_APP_ID"]
APP_SECRET = st.secrets["FEISHU_APP_SECRET"]
APP_TOKEN = st.secrets["FEISHU_APP_TOKEN"]
TABLE_ID_STUDENTS = st.secrets["TABLE_ID_STUDENTS"]
TABLE_ID_RECORDS = st.secrets["TABLE_ID_RECORDS"]

# 业务规则配置
REVIEW_DAYS = [1, 2, 3, 5, 7, 9, 12, 14, 17, 21]
LEARN_CONTENTS = [
    "单词", "大学单词", "雅思单词", "小学阅读", "初中阅读",
    "初中语法", "高中阅读", "高中完型", "长难句", "雅思", "托福", "四六级"
]
WORD_ONLY_CONTENTS = ["单词", "旧数据补录", "导入"]
HOURS_OPTIONS = [float(x) / 2 for x in range(1, 21)]
STATUS_OPTIONS = ["在读/上课", "停课/休假", "结课/毕业", "更换教练"]
GRADE_OPTIONS = ["未填写", "小学", "初一", "初二", "初三", "高一", "高二", "高三", "大学", "成人"]
ANIMAL_EMOJIS = ["🐱", "🐶", "🦊", "🐼", "🐨", "🐯", "🐰", "🦆", "🐸", "🦁"]

TEMPLATE_SYS_KEY = "**SYSTEM_FEEDBACK_TEMPLATES_V2**"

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
if "feedback_templates" not in st.session_state:
    st.session_state["feedback_templates"] = dict(DEFAULT_TEMPLATES)
if "generated_feedback_text" not in st.session_state:
    st.session_state["generated_feedback_text"] = ""

# -------------------------- 2. 核心工具函数 --------------------------

def get_tenant_access_token():
    url = "[https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal](https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal)"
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
    url = f"[https://open.feishu.cn/open-apis/bitable/v1/apps/](https://open.feishu.cn/open-apis/bitable/v1/apps/){APP_TOKEN}/tables/{table_id}/records?page_size=500"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.get(url, headers=headers, timeout=15)
        items = r.json().get("data", {}).get("items", [])
        if not items:
            return pd.DataFrame()
        data = []
        for item in items:
            f = dict(item.get("fields", {}))
            f["record_id"] = item.get("record_id")
            data.append(f)
        return pd.DataFrame(data)
    except Exception as e:
        print(f"拉取数据异常:{e}")
        return pd.DataFrame()

def add_feishu_record(table_id, fields):
    token = get_tenant_access_token()
    if not token:
        return {"code": -1, "msg": "获取token失败"}
    url = f"[https://open.feishu.cn/open-apis/bitable/v1/apps/](https://open.feishu.cn/open-apis/bitable/v1/apps/){APP_TOKEN}/tables/{table_id}/records"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    forbidden = [
        "record_id", "显示日期", "标签", "小计", "单价", "分类",
        "dt", "月份", "学习日期_dt", "dt_obj", "统计课型", "序号",
        "总课时(h)", "上课日期", "日期文字", "parse_date", "parse_dt", "_dt"
    ]
    clean_f = {k: v for k, v in fields.items() if k not in forbidden}
    try:
        r = requests.post(url, headers=headers, json={"fields": clean_f}, timeout=12)
        return r.json()
    except Exception as e:
        print(f"新增记录异常:{e}")
        return {"code": -1, "msg": str(e)}

def update_feishu_record(table_id, record_id, fields):
    token = get_tenant_access_token()
    if not token:
        return {"code": -1, "msg": "获取token失败"}
    url = f"[https://open.feishu.cn/open-apis/bitable/v1/apps/](https://open.feishu.cn/open-apis/bitable/v1/apps/){APP_TOKEN}/tables/{table_id}/records/{record_id}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        r = requests.put(url, headers=headers, json={"fields": fields}, timeout=12)
        return r.json()
    except Exception as e:
        return {"code": -1, "msg": str(e)}

def delete_feishu_record(table_id, record_id):
    token = get_tenant_access_token()
    if not token:
        return {"code": -1, "msg": "获取token失败"}
    url = f"[https://open.feishu.cn/open-apis/bitable/v1/apps/](https://open.feishu.cn/open-apis/bitable/v1/apps/){APP_TOKEN}/tables/{table_id}/records/{record_id}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.delete(url, headers=headers, timeout=12)
        return r.json()
    except Exception as e:
        return {"code": -1, "msg": str(e)}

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
    ln_dates_str = "\n".join([
        datetime.datetime.strptime(d, "%Y-%m-%d").strftime("%m月%d日单词学习内容")
        for d in sorted_ln
    ])
    return (
        f"【21天抗遗忘单词复习提醒】\n\n"
        f"{rv_date_str}复习内容为：\n\n"
        f"{ln_dates_str}\n\n"
        f"请{name}同学抽出时间复习 巩固单词印象 加油哦💪期待下次的课堂哦"
    )

def execute_undo():
    cache = st.session_state.get("undo_cache")
    if not (isinstance(cache, dict) and "action" in cache):
        return False, "无缓存操作"
    action = cache["action"]
    table_id = cache["table_id"]
    record_id = cache.get("record_id")
    origin_fields = cache.get("origin_fields")
    if action == "add":
        if not record_id:
            return False, "add操作无record_id"
        res = delete_feishu_record(table_id, record_id)
        return (True, "撤销新增成功，已删除记录") if res.get("code") == 0 else (False, f"删除失败:{res}")
    elif action == "delete":
        if not origin_fields:
            return False, "delete操作缺少原始字段"
        res = add_feishu_record(table_id, origin_fields)
        return (True, "撤销删除成功，已恢复记录") if res.get("code") == 0 else (False, f"恢复新增失败:{res}")
    return False, "未知操作类型"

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

# -------------------------- 3. 全局页面样式 --------------------------

st.set_page_config(page_title="FishTeacher", layout="wide", page_icon="🐟")
st.markdown("""
<style>
.stButton > button { width: 100%; border-radius: 10px; padding: 0.55rem 0.8rem; }
</style>
""", unsafe_allow_html=True)

st.markdown("### 🐟 FishTeacher")
st.caption("掌上拇指便捷管理")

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
    with col2:
        if st.button("📝 快速录课"): st.session_state["menu_choice"] = "录入"; st.rerun()

# --- 复习提醒模块 ---
elif st.session_state["menu_choice"] == "提醒":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("🔍 复习提醒")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if not r_df.empty and "学习日期" in r_df.columns:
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
                    reminders.setdefault(n, []).append(row["dt"].strftime("%Y-%m-%d"))
        if reminders:
            for name, dates in reminders.items():
                with st.container(border=True):
                    st.markdown(f"👤 **{name}**")
                    st.code(generate_wechat_msg(name, q_date, dates), language=None)
        else:
            st.info("今日该学生无复习任务")
    else:
        st.info("暂无上课记录")

# --- 账目&明细 ---
elif st.session_state["menu_choice"] == "account":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📊 账目&明细")
    r_df = fetch_feishu_data(TABLE_ID_RECORDS)
    if r_df.empty:
        st.info("暂无上课记录")
    else:
        r_df["dt_obj"] = pd.to_datetime(r_df["学习日期"], unit="ms", errors="coerce")
        r_df["月份"] = r_df["dt_obj"].dt.strftime("%Y-%m")
        r_df["日期文字"] = r_df["dt_obj"].dt.strftime("%Y-%m-%d")
        months = sorted(r_df["月份"].dropna().unique(), reverse=True)
        target_m = st.selectbox("📅 选择月份", months)
        m_df = r_df[r_df["月份"] == target_m].copy()
        m_df["单价"] = m_df["学习内容"].apply(get_unit_price)
        m_df["课时"] = pd.to_numeric(m_df["课时"], errors="coerce").fillna(0)
        m_df["小计"] = m_df["课时"] * m_df["单价"]

        col_metric_1, col_metric_2 = st.columns(2)
        with col_metric_1:
            st.metric("💰 本月总薪资", f"¥{m_df['小计'].sum():,.0f}")
        with col_metric_2:
            st.metric("⌛ 本月总课时", f"{m_df['课时'].sum():.1f} h")

        st.divider()
        st.dataframe(m_df[["姓名", "日期文字", "学习内容", "课时", "单价", "小计"]], use_container_width=True, hide_index=True)

# --- 快速录课 ---
elif st.session_state["menu_choice"] == "录入":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("📝 快速录课")
    s_df = fetch_feishu_data(TABLE_ID_STUDENTS)
    active_s = sorted(
        s_df[(s_df["状态"] == "在读/上课") & (s_df["姓名"] != TEMPLATE_SYS_KEY)]["姓名"].tolist()
    ) if not s_df.empty else []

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
            if real_time_record_df[(real_time_record_df["姓名"] == name) & (real_time_record_df["parse_date"] == date)].shape[0] > 0:
                duplicate = True

        if duplicate:
            st.toast(f"⚠️ 重复录入：{name} 在 {date} 已经存在一节课！同一天只能录入1节课", icon="⚠️")
        else:
            ts = int(datetime.datetime.combine(date, datetime.time()).timestamp() * 1000)
            new_fields = {"姓名": name, "学习日期": ts, "学习内容": content, "课时": hour}
            resp = add_feishu_record(TABLE_ID_RECORDS, new_fields)
            if resp.get("code") != 0:
                st.toast(f"❌ 录入接口报错：{resp.get('msg', '未知错误')}", icon="❌")
            else:
                new_remain = 0.0
                stu_row = s_df[s_df["姓名"] == name]
                if not stu_row.empty:
                    s_record_id = stu_row.iloc[0]["record_id"]
                    current_remain = float(stu_row.iloc[0].get("剩余课时", 0) or 0)
                    new_remain = max(0.0, round(current_remain - float(hour), 2))
                    update_feishu_record(TABLE_ID_STUDENTS, s_record_id, {"剩余课时": new_remain})
                emoji = random.choice(ANIMAL_EMOJIS)
                st.toast(f"{emoji} 同步成功！已扣除 {name} 课时 {hour}h (剩余: {new_remain}h)", icon="✅")
                st.rerun()

# --- 学生档案 & 反馈生成 ---
elif st.session_state["menu_choice"] == "名册":
    if st.button("🏠 返回主菜单"): back_home()
    st.header("👥 学生档案 & 课堂反馈")

    s_df_raw = fetch_feishu_data(TABLE_ID_STUDENTS)
    r_df_all = fetch_feishu_data(TABLE_ID_RECORDS)

    cloud_tpls = load_templates_from_feishu(s_df_raw)
    if cloud_tpls and not st.session_state.get("tpl_v2_loaded"):
        merged = dict(DEFAULT_TEMPLATES)
        merged.update(cloud_tpls)
        st.session_state["feedback_templates"] = merged
        st.session_state["tpl_v2_loaded"] = True

    s_df = s_df_raw[s_df_raw["姓名"] != TEMPLATE_SYS_KEY].copy() if (not s_df_raw.empty and "姓名" in s_df_raw.columns) else s_df_raw

    with st.expander("➕ 添加新学员", expanded=False):
        with st.form("add_stu_form"):
            n = st.text_input("姓名")
            grade = st.selectbox("年级", GRADE_OPTIONS)
            s_status = st.selectbox("状态", STATUS_OPTIONS)
            init_hours = st.number_input("初始总剩余课时 (h)", min_value=0.0, max_value=200.0, value=0.0, step=0.5)
            info = st.text_area("基础档案信息")
            if st.form_submit_button("确认入库"):
                if n.strip():
                    if not s_df.empty and n.strip() in s_df["姓名"].tolist():
                        st.toast(f"⚠️ 学生【{n.strip()}】档案已存在！", icon="⚠️")
                    else:
                        new_stu_fields = {
                            "姓名": n.strip(),
                            "年级": grade,
                            "状态": s_status,
                            "剩余课时": init_hours,
                            "基础信息": info
                        }
                        resp = add_feishu_record(TABLE_ID_STUDENTS, new_stu_fields)
                        if resp.get("code") == 0:
                            st.toast(f"{random.choice(ANIMAL_EMOJIS)} 学员入库成功！", icon="✅")
                            st.rerun()
                        else:
                            st.toast(f"❌ 入库失败：{resp.get('msg', '未知错误')}", icon="❌")

    if not s_df.empty:
        st.divider()
        st.subheader("✉️ 生成课堂反馈")

        stu_list = sorted(s_df["姓名"].dropna().unique().tolist())
        tpl_list = list(st.session_state["feedback_templates"].keys())

        c1, c2 = st.columns(2)
        with c1:
            selected_stu = st.selectbox("1. 选择学生", stu_list, key="fb_stu_select")
        with c2:
            selected_tpl_name = st.selectbox("2. 选择模板", tpl_list, key="fb_tpl_select")

        stu_row = s_df[s_df["姓名"] == selected_stu].iloc[0]
        default_rem_h = float(stu_row.get("剩余课时", 0) or 0)

        extra_ctx = {
            "姓名": selected_stu,
            "上课时间": f"{datetime.date.today().strftime('%m月%d日')} 18:00-19:00",
            "上课课时": "1",
            "实际消课时": "1",
            "剩余课时": f"{default_rem_h:g}",
            "总课时": format_hour_text(default_rem_h + 1),
            "上课老师": "王老师",
            "所学教材": "小学考纲 finished\n初中考纲 finished",
            "训练内容": "初中中级阅读",
            "正确率": "85%",
            "阅读篇数": "2篇",
            "课堂反馈": "课堂专注度较高，需保持按时复习节奏。",
            "复习单词数": "100",
            "复习遗忘数": "34",
            "新学单词数": "20",
            "新学遗忘数": "0",
            "共识记单词数": "54",
            "课堂表现": "课堂专注度较高，课下需保持按时复习节奏。",
            "未练词汇": "0",
            "发音注意": "0",
            "词汇拓展": "# eager\n英 /ˈiːɡə(r)/ 美 /ˈiːɡər/\n✅ 核心释义：热切的；渴望的"
        }

        if st.button("✨ 生成反馈文案"):
            tpl_str = st.session_state["feedback_templates"].get(selected_tpl_name, "")
            st.session_state["generated_feedback_text"] = render_custom_template(tpl_str, extra_ctx)

        if st.session_state.get("generated_feedback_text"):
            st.code(st.session_state["generated_feedback_text"], language=None)