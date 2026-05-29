# app.py
import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="수업 활동 점검 대시보드", layout="wide")

# --- 헤더 / 업로드 ---
st.title("수업 활동 점검 대시보드")
st.caption("학생 이름 대신 student_id 표시 옵션 제공 · 민감 정보 업로드 금지")

uploaded = st.file_uploader("CSV 업로드", type=["csv"])

# --- 사이드바 설정 ---
with st.sidebar:
    st.header("필터 / 설정")
    anonymize = st.toggle("이름 비식별화( student_id 표시 )", value=True)
    score_min, score_max = st.slider("점수 범위", 0, 100, (0, 100))
    threshold = st.slider("보완 필요 임계값", 0, 100, 60)
    remark_keywords = st.text_input("보완 키워드(쉼표로 구분)", value="재평가,부족,보완")

def validate_columns(df: pd.DataFrame):
    required = {"class", "group", "student_id", "submitted", "score"}
    missing = required - set(df.columns)
    return missing

def normalize(df: pd.DataFrame):
    # submitted 컬럼 정규화
    df = df.copy()
    if df["submitted"].dtype == bool:
        pass
    else:
        df["submitted"] = df["submitted"].astype(str).str.strip().str.lower().isin(
            ["true", "t", "1", "yes", "y", "제출", "submitted"]
        )
    # 점수 범위 클리핑 및 숫자화
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df.loc[~df["submitted"], "score"] = np.nan
    df["score"] = df["score"].clip(lower=score_min, upper=score_max)
    # 이름 비식별화
    if anonymize and "student_name" in df.columns:
        df["display_name"] = df["student_id"]
    else:
        df["display_name"] = df.get("student_name", df["student_id"])
    return df

def summary_text(overall, top_classes, bottom_classes, high_remed_groups):
    return (
        f"전체 제출률은 {overall['submit_rate']:.0%}, 평균 점수는 "
        f"{overall['avg_score']:.1f}점입니다. 미제출은 {overall['missing']}명, "
        f"보완 필요는 {overall['need_remed']}명입니다.\n"
        f"- 제출률 상위 반: {', '.join(top_classes)}\n"
        f"- 제출률 하위 반: {', '.join(bottom_classes)}\n"
        f"- 보완 필요 비율 높은 모둠: {', '.join(high_remed_groups)}"
    )

if uploaded is not None:
    df = pd.read_csv(uploaded)
    missing = validate_columns(df)
    if missing:
        st.error(f"필수 컬럼이 없습니다: {', '.join(missing)}")
        st.stop()

    df = normalize(df)

    # 동적 필터 옵션
    classes = sorted(df["class"].dropna().unique())
    sel_classes = st.sidebar.multiselect("반 선택", classes, default=classes)
    df_f = df[df["class"].isin(sel_classes)]
    groups = sorted(df_f["group"].dropna().unique())
    sel_groups = st.sidebar.multiselect("모둠 선택", groups, default=groups)
    df_f = df_f[df_f["group"].isin(sel_groups)]

    # 보완 필요 규칙
    kw = [k.strip() for k in remark_keywords.split(",") if k.strip()]
    has_kw = (
        df_f.get("remarks", "")
        .astype(str)
        .str.contains("|".join(map(pd.regex.escape, kw)), case=False, na=False)
        if kw else pd.Series(False, index=df_f.index)
    )
    need_remed = (df_f["score"] < threshold) | has_kw

    # KPI 계산
    total = len(df_f)
    submitted_n = int(df_f["submitted"].sum())
    missing_n = int((~df_f["submitted"]).sum())
    submit_rate = submitted_n / total if total else 0
    avg_score = float(df_f.loc[df_f["submitted"], "score"].mean()) if submitted_n else 0
    need_remed_n = int(need_remed.sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("제출률", f"{submit_rate:.0%}")
    c2.metric("평균 점수", f"{avg_score:.1f}")
    c3.metric("미제출", f"{missing_n}명")
    c4.metric("보완 필요", f"{need_remed_n}명")

    # 시각화: 모둠별
    import altair as alt
    grp = df_f.groupby("group").agg(
        submit_rate=("submitted", "mean"),
        avg_score=("score", "mean"),
        missing=("submitted", lambda s: (~s).sum()),
        total=("submitted", "size"),
        remed_rate=(need_remed, "mean"),
    ).reset_index()

    tabs = st.tabs(["모둠별 제출률", "모둠별 평균 점수"])
    with tabs[0]:
        chart1 = alt.Chart(grp).mark_bar(color="#2E86DE").encode(
            x=alt.X("group:N", title="모둠"),
            y=alt.Y("submit_rate:Q", title="제출률", axis=alt.Axis(format="%")),
            tooltip=["group", alt.Tooltip("submit_rate:Q", format=".0%"), "missing", "total"],
        )
        st.altair_chart(chart1, use_container_width=True)
    with tabs[1]:
        chart2 = alt.Chart(grp).mark_bar(color="#10AC84").encode(
            x=alt.X("group:N", title="모둠"),
            y=alt.Y("avg_score:Q", title="평균 점수"),
            tooltip=["group", alt.Tooltip("avg_score:Q", format=".1f"), "total"],
        )
        st.altair_chart(chart2, use_container_width=True)

    # 목록: 미제출, 보완 필요
    st.subheader("미제출 목록")
    st.dataframe(
        df_f.loc[~df_f["submitted"], ["class", "group", "display_name", "student_id"]],
        use_container_width=True,
    )

    st.subheader("보완 필요 목록")
    st.dataframe(
        df_f.loc[need_remed, ["class", "group", "display_name", "student_id", "score", "remarks"]]
        .sort_values(["class", "group", "score"]),
        use_container_width=True,
    )

    # 회의용 요약
    st.subheader("회의용 요약")
    # 상하위 반 산출
    cls_sum = df_f.groupby("class")["submitted"].mean().sort_values(ascending=False)
    top_classes = [f"{k}({v:.0%})" for k, v in cls_sum.head(3).items()]
    bottom_classes = [f"{k}({v:.0%})" for k, v in cls_sum.tail(3).items()]
    high_remed = grp.sort_values("remed_rate", ascending=False).head(3)
    high_remed_groups = [f"{r['group']}({r['remed_rate']:.0%})" for _, r in high_remed.iterrows()]

    overall = dict(submit_rate=submit_rate, avg_score=avg_score, missing=missing_n, need_remed=need_remed_n)
    text = summary_text(overall, top_classes, bottom_classes, high_remed_groups)
    st.text_area("요약", value=text, height=160)
    st.download_button("요약 .txt 다운로드", data=text, file_name="회의용_요약.txt", mime="text/plain")
else:
    st.info("CSV를 업로드하면 대시보드가 표시됩니다.")
