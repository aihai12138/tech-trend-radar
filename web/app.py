"""Streamlit 看板：阶段地图 + 趋势曲线 + 判定证据 + 回测结果。

所有数字都来自 data/trends.db 里的真实采集数据，看板不做任何编造。
数据不够时明确提示去补采，而不是画一张空壳图糊弄人。

启动：streamlit run web/app.py
"""
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from analyzer.features import load_matrix, extract, SIGNAL_ROLES
from analyzer.model import judge_all, judge, STAGES
from experiments.backtest import RESULTS_DIR
from storage.database import Database

st.set_page_config(
    page_title="技术趋势雷达",
    page_icon="📡",
    layout="wide",
)

STAGE_COLORS = {
    "emerging": "#7c9cff",
    "early": "#f0b429",
    "breakout": "#ff4b4b",
    "mature": "#36b37e",
    "declining": "#8993a4",
}
ROLE_LABELS = {
    "adoption": "采用度 (npm 下载)",
    "pain": "采用痛点 (SO 提问)",
    "attention": "社区热度 (HN 讨论)",
}


@st.cache_data(ttl=60)
def get_matrix():
    return load_matrix(Database())


matrix = get_matrix()

st.title("📡 技术趋势雷达")
st.caption(
    "用公开数据判断技术所处的生命周期阶段 · "
    "数据来自 GitHub / Stack Overflow / npm / Hacker News 公开 API"
)

if not matrix:
    st.warning("数据库里还没有数据。先运行：`python run_collector.py --history`")
    st.stop()

# ---------- 数据状态：先交代数据够不够，再看结论 ----------
st.subheader("数据状态")
status_rows = []
for tech, sources in matrix.items():
    months = sorted({m for s in sources.values() for m in s.keys()})
    status_rows.append({
        "技术": tech,
        "历史月份": len(months),
        "覆盖信号": ", ".join(ROLE_LABELS.get(SIGNAL_ROLES[s], s) for s in sources),
        "区间": f"{months[0]} ~ {months[-1]}" if months else "-",
    })
st.dataframe(pd.DataFrame(status_rows), width="stretch", hide_index=True)

n_tech = len(matrix)
if n_tech < 5:
    st.info(
        f"当前只有 {n_tech} 项技术的历史数据，样本偏少。"
        "可运行 `python run_collector.py --history` 采集配置里的全部技术后再看结论。"
    )

# ---------- 阶段地图 ----------
st.subheader("阶段地图")
verdicts = judge_all(matrix)
map_df = pd.DataFrame([{
    "技术": v.tech,
    "阶段": v.stage_zh,
    "stage": v.stage,
    "动能": v.momentum,
    "一致度": v.consensus,
    "置信度": v.confidence,
    "可用信号数": len(v.available_roles),
} for v in verdicts])

fig = go.Figure()
for stage in STAGES:
    part = map_df[map_df["stage"] == stage]
    if part.empty:
        continue
    fig.add_trace(go.Scatter(
        x=part["动能"], y=part["一致度"],
        mode="markers+text",
        text=part["技术"], textposition="top center",
        marker=dict(
            size=part["置信度"] * 40 + 10,
            color=STAGE_COLORS[stage],
            opacity=0.85,
            line=dict(width=2, color="white"),
        ),
        name=STAGES[stage],
        hovertemplate=(
            "%{text}<br>动能 %{x:+.1%}<br>一致度 %{y:.0%}<br>"
            "<extra>%{fullData.name}</extra>"
        ),
    ))
fig.add_vline(x=0, line_dash="dash", line_color="gray", opacity=0.5)
fig.update_layout(
    xaxis_title="增长动能（月均对数增长率，加权）",
    yaxis_title="信号一致度（方向相同的信号占比）",
    height=460,
    hovermode="closest",
    legend_title="判定阶段",
)
st.plotly_chart(fig, width="stretch")

# ---------- 单技术详情 ----------
st.subheader("技术详情")
selected = st.selectbox("选择技术", sorted(matrix.keys()))
if selected:
    v = judge(extract(matrix, selected))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("阶段", v.stage_zh)
    c2.metric("置信度", f"{v.confidence:.0%}")
    c3.metric("增长动能", f"{v.momentum:+.1%}")
    c4.metric("信号一致度", f"{v.consensus:.0%}")

    feat = extract(matrix, selected)
    fig2 = go.Figure()
    for role, label in ROLE_LABELS.items():
        sf = feat.signal(role)
        if not sf or not sf.available:
            continue
        # 归一化到自身历史 z-score，让千万级下载和个位数提问能画在一张图上
        vals = []
        for val in sf.values:
            if val is None:
                vals.append(None)
            else:
                valid = [x for x in sf.values if x is not None]
                mean = sum(valid) / len(valid)
                sd = (sum((x - mean) ** 2 for x in valid) / len(valid)) ** 0.5
                vals.append((val - mean) / sd if sd else 0.0)
        fig2.add_trace(go.Scatter(
            x=feat.months, y=vals, mode="lines+markers",
            name=label, connectgaps=True,
        ))
    fig2.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.5)
    fig2.update_layout(
        title="三信号趋势（各自历史内 z-score 标准化，因此可直接对比）",
        xaxis_title="月份", yaxis_title="相对位置（σ）", height=400,
    )
    st.plotly_chart(fig2, width="stretch")

    col_a, col_b = st.columns([2, 1])
    with col_a:
        st.markdown("**判定依据**")
        for e in v.evidence:
            st.markdown(f"- {e}")
    with col_b:
        st.markdown("**数据警告**")
        if v.warnings:
            for w in v.warnings:
                st.warning(w)
        else:
            st.success("信号完整，无缺失")

# ---------- 回测结果 ----------
st.subheader("回测验证")
summary_path = RESULTS_DIR / "backtest_summary.json"
if not summary_path.exists():
    st.info("还没跑回测。运行：`python experiments/backtest.py`")
else:
    with open(summary_path, "r", encoding="utf-8") as f:
        summary = json.load(f)
    b1, b2, b3 = st.columns(3)
    b1.metric("可判定样本", summary.get("evaluable_observations", 0))
    b2.metric("多信号融合命中率",
              f"{summary['fusion_accuracy']:.0%}" if summary.get("fusion_accuracy") is not None else "N/A")
    b3.metric("单信号 baseline",
              f"{summary['baseline_accuracy']:.0%}" if summary.get("baseline_accuracy") is not None else "N/A")
    st.caption(summary.get("sample_warning", ""))

    rows_path = RESULTS_DIR / "backtest_rows.csv"
    if rows_path.exists():
        df = pd.read_csv(rows_path)
        st.dataframe(
            df.rename(columns={
                "tech": "技术", "cutoff": "判定月份",
                "fusion_stage": "融合判定", "baseline_stage": "单信号判定",
                "future_change": "未来3月真实变化", "fusion_hit": "融合命中",
                "baseline_hit": "单信号命中", "proxy": "代理指标",
            }),
            width="stretch", hide_index=True,
        )
