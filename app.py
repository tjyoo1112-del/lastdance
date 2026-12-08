import os
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

# 1. 페이지 설정 (반드시 최상단 위치)
st.set_page_config(
    page_title="소아지킴이 | 야간·휴일 소아의료 대시보드",
    page_icon="🏥",
    layout="wide"
)

# ==========================================
# 2. 데이터 로드 및 표준화 (@st.cache_data)
# ==========================================
@st.cache_data
def load_data(csv_path="merged.csv"):
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # 파생 컬럼 누락 시 자동 생성 (안전 장치)
    if "시도" not in df.columns and "dutyAddr" in df.columns:
        df["시도"] = df["dutyAddr"].str.split().str[0]
    if "평일_야간진료_여부" not in df.columns:
        weekday_end = df[[f"dutyTime{i}c" for i in range(1, 6)]]
        df["평일_야간진료_여부"] = (weekday_end >= 2000).any(axis=1).map({True: "가능", False: "불가"})
    if "일요일_진료_여부" not in df.columns:
        df["일요일_진료_여부"] = df["dutyTime7c"].notna().map({True: "가능", False: "불가"})
    if "공휴일_진료_여부" not in df.columns:
        df["공휴일_진료_여부"] = df["dutyTime8c"].notna().map({True: "가능", False: "불가"})
    if "달빛어린이병원_여부" not in df.columns:
        weekday_end = df[[f"dutyTime{i}c" for i in range(1, 6)]]
        df["달빛어린이병원_여부"] = (
            (weekday_end >= 2300).any(axis=1)
            & (df["일요일_진료_여부"].eq("가능") | df["공휴일_진료_여부"].eq("가능"))
        ).map({True: "달빛어린이병원", False: "일반소아의료기관"})

    return df

# ==========================================
# 3. 핵심 분석 및 시각화 함수 (단계 3 검증 완료)
# ==========================================
def filter_data(df, sidos, div_names, time_cond):
    f = df.copy()
    if sidos:
        f = f[f["시도"].isin(sidos)]
    if div_names and "dutyDivNam" in f.columns:
        f = f[f["dutyDivNam"].isin(div_names)]

    if time_cond == "평일 야간(20시 이후)":
        f = f[f["평일_야간진료_여부"] == "가능"]
    elif time_cond == "일요일 진료":
        f = f[f["일요일_진료_여부"] == "가능"]
    elif time_cond == "달빛어린이병원":
        f = f[f["달빛어린이병원_여부"].str.contains("달빛어린이병원", na=False)]
    return f

def kpi(f):
    if f is None or len(f) == 0:
        return {"total_count": 0, "moon_count": 0, "night_rate": 0.0, "sunday_rate": 0.0, "night_per_10k": 0.0}

    total_count = int(len(f))
    moon_count = int(f["달빛어린이병원_여부"].str.contains("달빛어린이병원", na=False).sum())
    night_rate = round((f["평일_야간진료_여부"] == "가능").mean() * 100, 1)
    sunday_rate = round((f["일요일_진료_여부"] == "가능").mean() * 100, 1)

    if "시도_영유아인구_0_9세" in f.columns:
        sido_pop = f[["시도", "시도_영유아인구_0_9세"]].drop_duplicates()["시도_영유아인구_0_9세"].sum()
        night_cnt = (f["평일_야간진료_여부"] == "가능").sum()
        night_per_10k = round((night_cnt / sido_pop) * 10000, 2) if sido_pop > 0 else 0.0
    else:
        night_per_10k = 0.0

    return {
        "total_count": total_count,
        "moon_count": moon_count,
        "night_rate": night_rate,
        "sunday_rate": sunday_rate,
        "night_per_10k": night_per_10k
    }

def plot_sido_bar(f):
    agg = f.groupby("시도").agg(
        야간진료수=("평일_야간진료_여부", lambda s: (s == "가능").sum()),
        달빛병원수=("달빛어린이병원_여부", lambda s: s.str.contains("달빛어린이병원", na=False).sum())
    ).reset_index()

    if "시도_영유아인구_0_9세" in f.columns:
        pop = f[["시도", "시도_영유아인구_0_9세"]].drop_duplicates()
        agg = agg.merge(pop, on="시도", how="left")
        agg["영유아 1만명당 야간진료"] = (agg["야간진료수"] / agg["시도_영유아인구_0_9세"] * 10000).round(2)
        agg["영유아 1만명당 달빛병원"] = (agg["달빛병원수"] / agg["시도_영유아인구_0_9세"] * 10000).round(2)
        y_cols = ["영유아 1만명당 야간진료", "영유아 1만명당 달빛병원"]
        y_label = "영유아 1만 명당 기관 수(개소)"
    else:
        y_cols = ["야간진료수", "달빛병원수"]
        y_label = "기관 수(개소)"

    agg = agg.sort_values(by=y_cols[0], ascending=False)
    fig = px.bar(
        agg, x="시도", y=y_cols, barmode="group",
        title="① 시도별 영유아 1만 명당 야간·달빛어린이병원 비교",
        labels={"value": y_label, "variable": "구분"}
    )
    fig.update_layout(legend=dict(orientation="h", y=1.15, x=0))
    return fig

def plot_corr_scatter(f):
    if "시도_영유아비율(%)" not in f.columns or "시도_영유아인구_0_9세" not in f.columns:
        return go.Figure()

    agg = f.groupby("시도").agg(
        야간진료수=("평일_야간진료_여부", lambda s: (s == "가능").sum()),
        영유아비율=("시도_영유아비율(%)", "first"),
        영유아인구=("시도_영유아인구_0_9세", "first")
    ).reset_index()
    agg["1만명당_야간기관"] = (agg["야간진료수"] / agg["영유아인구"] * 10000).round(2)

    fig = px.scatter(
        agg, x="영유아비율", y="1만명당_야간기관",
        text="시도", size="영유아인구",
        title="② 영유아 비율(%) vs 1만 명당 야간진료 기관 수",
        labels={"영유아비율": "영유아(0~9세) 인구 비율(%)", "1만명당_야간기관": "1만 명당 야간기관(개소)"}
    )
    fig.update_traces(textposition="top center")
    return fig

def plot_type_dist(f):
    rows = []
    for gubun, grp in f.groupby("달빛어린이병원_여부"):
        rows.append({
            "운영유형": gubun,
            "평일 야간(20시~)": round((grp["평일_야간진료_여부"] == "가능").mean() * 100, 1),
            "일요일 진료": round((grp["일요일_진료_여부"] == "가능").mean() * 100, 1),
            "공휴일 진료": round((grp["공휴일_진료_여부"] == "가능").mean() * 100, 1),
        })
    melted = pd.DataFrame(rows).melt(id_vars="운영유형", var_name="진료시간대", value_name="가능비율(%)")

    fig = px.bar(
        melted, x="진료시간대", y="가능비율(%)", color="운영유형",
        barmode="group", text="가능비율(%)",
        title="③ 운영유형별 야간 · 일요일 · 공휴일 진료 비율(%)"
    )
    fig.update_traces(texttemplate="%{text}%", textposition="outside")
    fig.update_yaxes(range=[0, 115], title="진료 가능 비율(%)")
    fig.update_layout(legend=dict(orientation="h", y=1.15, x=0))
    return fig

# ==========================================
# 4. 대시보드 UI 구성 (사이드바 → 제목 → KPI → 차트 → 데이터 보기)
# ==========================================
df = load_data("merged.csv")

# 사이드바 필터
st.sidebar.header("🔍 지역 및 진료 조건 필터")

all_sidos = sorted(df["시도"].dropna().unique().tolist())
selected_sidos = st.sidebar.multiselect(
    "1. 시도 선택",
    options=all_sidos,
    default=all_sidos
)

if "dutyDivNam" in df.columns:
    all_divs = sorted(df["dutyDivNam"].dropna().unique().tolist())
    default_divs = [d for d in ["의원", "병원", "종합병원"] if d in all_divs]
    selected_divs = st.sidebar.multiselect(
        "2. 기관종별 선택",
        options=all_divs,
        default=default_divs if default_divs else all_divs
    )
else:
    selected_divs = None

selected_time = st.sidebar.selectbox(
    "3. 진료 시간대 조건",
    options=["전체 기관", "평일 야간(20시 이후)", "일요일 진료", "달빛어린이병원"],
    index=0
)

# 데이터 필터링 및 빈 데이터(0행) 방어 처리
f = filter_data(df, selected_sidos, selected_divs, selected_time)

# 상단 질문 제목
st.title("영유아 인구 비율이 높은 지역일수록 야간·휴일 진료 소아과와 달빛어린이병원이 충분할까?")
st.caption("A반 소아지킴이 팀 | 공공데이터포털 소아청소년과·달빛어린이병원 현황 및 행정안전부 주민등록 인구통계 기반")

if len(f) == 0:
    st.warning("선택한 조건에 해당하는 의료기관이 없습니다. 왼쪽 사이드바에서 필터 조건을 넓혀 주세요.")
    st.stop()

# KPI 3개 카드
metrics = kpi(f)
col1, col2, col3 = st.columns(3)
with col1:
    st.metric(
        label="선택 지역 소아의료기관 수",
        value=f"{metrics['total_count']:,}개소",
        delta=f"달빛어린이병원 {metrics['moon_count']}개소 포함"
    )
with col2:
    st.metric(
        label="평일 야간 · 일요일 진료 비율",
        value=f"야간 {metrics['night_rate']}%",
        delta=f"일요일 진료 {metrics['sunday_rate']}%"
    )
with col3:
    st.metric(
        label="영유아 1만 명당 야간진료 기관",
        value=f"{metrics['night_per_10k']}개소",
        delta="선택 지역 영유아 인구 기준"
    )

st.divider()

# 근거 차트 3종 배치
c1, c2, c3 = st.columns(3)
with c1:
    st.plotly_chart(plot_sido_bar(f), use_container_width=True)
with c2:
    st.plotly_chart(plot_corr_scatter(f), use_container_width=True)
with c3:
    st.plotly_chart(plot_type_dist(f), use_container_width=True)

# 데이터 보기 (접기)
with st.expander("📋 필터링된 의료기관 상세 데이터 보기"):
    show_cols = [c for c in ["시도", "시군구", "dutyName", "dutyDivNam", "달빛어린이병원_여부",
                             "평일_야간진료_여부", "일요일_진료_여부", "공휴일_진료_여부", "dutyTel1", "dutyAddr"] if c in f.columns]
    st.dataframe(f[show_cols], use_container_width=True)
