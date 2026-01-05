# # py -m streamlit run app.py 
import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, Tuple

# =========================
# ✅ STIBEE ACCESS TOKEN (하드코딩)
# =========================
STIBEE_ACCESS_TOKEN = "bb1360ae67155ad479dd3fa707b836970276a768bb9cd60ab414dbdb0feeec6ec4f7ed36479302efe04515949dd6cdc017e82d519939c153970a0ccbd92c3d5e"
BASE_URL = "https://api.stibee.com/v2"

st.set_page_config(page_title="카드 미등록 기관 확인", layout="wide")
st.title("💳 카드 미등록 기관 CRM")
st.caption("CSV로 카드미등록 추출 후, 스티비 주소록에 구독자 추가 및 그룹 할당(assign)")
# -------------------------
# 📊 오늘 작업 현황(간이 대시보드)
# -------------------------

def _parse_date_any(v: str) -> Optional[datetime]:
    """다양한 포맷을 최대한 관대하게 파싱.
    예) 2026-01-02, 2026. 01. 02., 2026. 1. 2.
    """
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None

    # 흔한 포맷들
    fmts = [
        "%Y-%m-%d",
        "%Y.%m.%d",
        "%Y.%m.%d.",
        "%Y. %m. %d.",
        "%Y. %m. %d",
        "%Y/%m/%d",
    ]
    for f in fmts:
        try:
            return datetime.strptime(s, f)
        except Exception:
            pass

    # 숫자만 남겨서(YYYYMMDD) 재시도
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 8:
        try:
            return datetime.strptime(digits, "%Y%m%d")
        except Exception:
            return None
    return None


today_kst = datetime.now(timezone(timedelta(hours=9))).date()
today_key = today_kst.isoformat()

if "daily_stats" not in st.session_state:
    st.session_state["daily_stats"] = {}
if today_key not in st.session_state["daily_stats"]:
    st.session_state["daily_stats"][today_key] = {"created_checked": 0, "emailed": 0}

stats = st.session_state["daily_stats"][today_key]

st.subheader("📊 오늘 작업 현황")
m1, m2, m3 = st.columns([1, 1, 1])
with m1:
    st.metric("오늘 확인한 생성 기관 개수", int(stats.get("created_checked", 0)))
with m2:
    st.metric("이메일 발송한 기관 개수", int(stats.get("emailed", 0)))
with m3:
    if st.button("🔄 오늘 카운트 초기화", use_container_width=True):
        st.session_state["daily_stats"][today_key] = {"created_checked": 0, "emailed": 0}
        st.rerun()


# -------------------------
# 그룹명(파일명용): MMDD_카드미등록 (KST)
# -------------------------
KST = timezone(timedelta(hours=9))
default_file_name = f"{datetime.now(KST).strftime('%m%d')}_카드미등록"

# -------------------------
# Stibee 입력창: 주소록 id + 그룹 id + (옵션) 기관URL 사용자정의필드 key
# -------------------------
st.subheader("🔧 스티비 설정")
col1, col2, col3, col4 = st.columns([1, 1, 1.2, 1.8])

with col1:
    list_id = st.text_input("주소록 ID (listId)", placeholder="예: 123456")
with col2:
    group_id_str = st.text_input("그룹 ID (groupId)", placeholder="예: 987654")
with col3:
    org_url_field_key = st.text_input(
        "기관 URL 필드 key(선택)",
        value="org_url",
        help="스티비 주소록에 '사용자정의필드 key'가 실제로 존재할 때만 전송됩니다. 비워두면 URL 전송 안 함."
    )
with col4:
    download_name = st.text_input("다운로드 파일명(선택)", value=default_file_name)

def stibee_headers() -> dict:
    return {
        "Content-Type": "application/json",
        "AccessToken": STIBEE_ACCESS_TOKEN,
    }

def post_json(url: str, payload: dict, timeout: int = 30) -> Tuple[int, Any]:
    resp = requests.post(url, headers=stibee_headers(), json=payload, timeout=timeout)
    try:
        data = resp.json()
    except Exception:
        data = resp.text
    return resp.status_code, data

def parse_int_or_none(x: str) -> Optional[int]:
    x = (x or "").strip()
    if not x:
        return None
    try:
        return int(x)
    except ValueError:
        return None

group_id = parse_int_or_none(group_id_str)

def build_fields(name: str, org_url: str, org_url_key: str) -> Dict[str, str]:
    """
    - name은 스티비 기본 필드로 통상 허용됨 (예: 'name')
    - org_url은 '사용자정의필드 key'가 주소록에 존재할 때만 허용됨.
      (키가 없으면 Errors.List.InvalidSubscriberVar 발생)
    """
    fields: Dict[str, str] = {}
    if name:
        fields["name"] = name

    # 기관 URL은 "키가 입력되어 있고, 값도 있을 때만" 전송
    org_url_key = (org_url_key or "").strip()
    if org_url_key and org_url:
        fields[org_url_key] = org_url

    return fields

def add_or_update_subscriber(
    list_id: str,
    email: str,
    name: str = "",
    marketing_allowed: bool = True,
    org_url: str = "",
    org_url_key: str = "",
):
    """
    ✅ 구독자 추가/업데이트
    POST /v2/lists/{id}/subscribers
    """
    url = f"{BASE_URL}/lists/{list_id}/subscribers"
    fields = build_fields(name=name, org_url=org_url, org_url_key=org_url_key)

    payload = {
        "subscriber": {
            "email": email,
            "status": "subscribed",
            "marketingAllowed": marketing_allowed,
            "fields": fields
        },
        "updateEnabled": True
    }
    return post_json(url, payload)

def assign_subscriber_to_group(list_id: str, group_id: int, email: str):
    """
    ✅ 구독자 그룹 할당(assign)
    POST /v2/lists/{id}/groups/{groupId}/assign
    body: {"subscriber": "<email>"}
    """
    url = f"{BASE_URL}/lists/{list_id}/groups/{group_id}/assign"
    payload = {"subscriber": email}
    return post_json(url, payload)

def is_invalid_subscriber_var(resp_json: Any) -> bool:
    """
    에러 예:
    {
      "code":"Errors.List.InvalidSubscriberVar",
      "httpStatusCode":400,
      "message":"사용할 수 없는 사용자정의필드 입니다.",
      "values":{"field":"url"}
    }
    """
    if not isinstance(resp_json, dict):
        return False
    return resp_json.get("code") == "Errors.List.InvalidSubscriberVar"

def show_invalid_var_help(resp_json: Any):
    if not isinstance(resp_json, dict):
        return
    values = resp_json.get("values") or {}
    bad_field = values.get("field")
    if bad_field:
        st.warning(
            f"❗ 스티비 주소록에 사용자정의필드 key='{bad_field}'가 없어서 실패했습니다.\n\n"
            f"- 해결: 스티비 > 주소록 설정에서 사용자정의필드를 만들고 key를 '{bad_field}'로 맞추거나\n"
            f"- 이 앱에서 '기관 URL 필드 key'를 스티비에 존재하는 key로 바꿔주세요.\n"
            f"- 또는 key 입력칸을 비우면 URL은 전송하지 않습니다."
        )

# -------------------------
# 단일 이메일 테스트 UI
# -------------------------
st.subheader("🧪 한 명씩 추가")
t1, t2, t3 = st.columns([2, 2, 3])
with t1:
    test_email = st.text_input("테스트 이메일", placeholder="gildong.go@stibee.com")
with t2:
    test_name = st.text_input("테스트 이름", placeholder="고길동")
with t3:
    test_url = st.text_input("테스트 기관 URL(선택)", placeholder="https://trial-xxx.elice.io")

btnA, btnB = st.columns([1, 1])

with btnA:
    if st.button("➕ 테스트: 구독자 추가(주소록)", use_container_width=True):
        if not list_id.strip():
            st.error("주소록 ID(listId)를 입력해줘.")
        elif not STIBEE_ACCESS_TOKEN:
            st.error("코드 상단 STIBEE_ACCESS_TOKEN에 실제 토큰을 넣어줘.")
        elif not test_email.strip():
            st.error("테스트 이메일을 입력해줘.")
        else:
            status, data = add_or_update_subscriber(
                list_id=list_id.strip(),
                email=test_email.strip(),
                name=test_name.strip(),
                org_url=test_url.strip(),
                org_url_key=org_url_field_key.strip(),  # ✅ 여기 key로 전송(없으면 에러)
            )
            if 200 <= status < 300:
                st.success(f"구독자 추가 성공! (HTTP {status})")
            else:
                st.error(f"구독자 추가 실패 (HTTP {status})")
                if is_invalid_subscriber_var(data):
                    show_invalid_var_help(data)
            st.write("응답:", data)

with btnB:
    treat_409_as_ok = st.checkbox("409(이미 할당됨)도 성공 처리", value=True)
    if st.button("🏷️ 테스트: 그룹 할당(assign)", use_container_width=True):
        if not list_id.strip():
            st.error("주소록 ID(listId)를 입력해줘.")
        elif group_id is None:
            st.error("그룹 ID(groupId)를 정수로 입력해줘.")
        elif not STIBEE_ACCESS_TOKEN:
            st.error("코드 상단 STIBEE_ACCESS_TOKEN에 실제 토큰을 넣어줘.")
        elif not test_email.strip():
            st.error("테스트 이메일을 입력해줘.")
        else:
            status, data = assign_subscriber_to_group(list_id.strip(), group_id, test_email.strip())
            if 200 <= status < 300 or (treat_409_as_ok and status == 409):
                st.success(f"그룹 할당 성공 처리! (HTTP {status})")
            else:
                st.error(f"그룹 할당 실패 (HTTP {status})")
            st.write("응답:", data)
# -------------------------
# 📄 기관 CSV 예시 다운로드 (org 포맷)
# -------------------------
st.subheader("📄 기관 CSV 예시 다운로드")

example_org_csv = pd.DataFrame([
    {
        "작성한 일자": "2025. 12. 31.",
        "이름": "박찬우",
        "이메일": "99chanwoo@kakao.com",
        "URL": "https://trial-bakchanu.elice.io",
        "id": "12870",
    },
    {
        "작성한 일자": "2025. 12. 30.",
        "이름": "김영국",
        "이메일": "linkit@sa21c.com",
        "URL": "https://trial-sa21c.elice.io",
        "id": "12869",
    },
])

# 엑셀 더블클릭 오픈까지 고려하면 cp949가 가장 덜 깨짐
csv_str = example_org_csv.to_csv(index=False)   # 여기서는 encoding 옵션 빼기
csv_bytes = csv_str.encode("cp949", errors="replace")  # cp949 바이트로 변환

st.download_button(
    label="📥 기관 CSV 예시 파일 다운로드",
    data=csv_bytes,
    file_name="기관CSV_예시(org).csv",
    mime="text/csv",
)

st.caption(
    "⚠️ 엑셀에서 UTF-8 CSV를 더블클릭으로 열면 한글이 깨질 수 있어요. "
    "이 예시는 엑셀 호환을 위해 CP949로 제공됩니다."
)


# -------------------------
# CSV 업로드 + 카드미등록 추출(선택)
# -------------------------
st.subheader("📤 CSV 업로드(여러 명 처리용)")
org_file = st.file_uploader("기관 CSV 업로드", type=["csv"])
ss_file  = st.file_uploader("Superset CSV 업로드", type=["csv"])

def read_csv_smart(uploaded_file, dtype=str):
    encodings = ["utf-8", "utf-8-sig", "cp949", "euc-kr"]
    for enc in encodings:
        try:
            uploaded_file.seek(0)
            return pd.read_csv(uploaded_file, encoding=enc, dtype=dtype)
        except Exception:
            pass
    uploaded_file.seek(0)
    return pd.read_csv(uploaded_file, encoding="cp949", dtype=dtype, encoding_errors="replace")

result = None

if org_file and ss_file:
    org = read_csv_smart(org_file, dtype=str)
    ss  = read_csv_smart(ss_file, dtype=str)

    org.columns = org.columns.astype(str).str.strip()
    ss.columns  = ss.columns.astype(str).str.strip()

    # org에 organization_id 만들기
    if "organization_id" not in org.columns:
        if "id" not in org.columns:
            st.error("기관 CSV에 'id' 또는 'organization_id' 컬럼이 없습니다.")
            st.stop()
        org["organization_id"] = org["id"].astype(str).str.strip()
    else:
        org["organization_id"] = org["organization_id"].astype(str).str.strip()

    # superset 필수 컬럼 확인
    required_ss = {"organization_id", "card_created_at", "first_topup_at"}
    missing = required_ss - set(ss.columns)
    if missing:
        st.error(f"Superset CSV에 필요한 컬럼이 없습니다: {', '.join(sorted(missing))}")
        st.stop()

    ss["organization_id"] = ss["organization_id"].astype(str).str.strip()
    ss["first_topup_at"] = ss["first_topup_at"].fillna("").astype(str)
    # (원하면 card_created_at도 동일하게 문자열 유지)
    ss["card_created_at"] = ss["card_created_at"].fillna("").astype(str)

    # -----------------------------
    # 오늘 확인한 생성 기관 개수 자동 집계
    # -----------------------------
    created_candidates = ["기관생성일", "기관 생성일", "작성한 일자"]
    created_col = next((c for c in created_candidates if c in org.columns), None)

    if created_col:
        created_today_cnt = (
            org[created_col]
            .fillna("")
            .astype(str)
            .str.startswith(today_key)   # YYYY-MM-DD 로 시작하는지
            .sum()
        )
        # 오늘 값으로 덮어쓰기 (누적 X)
        stats["created_checked"] = int(created_today_cnt)
    else:
        stats["created_checked"] = 0


    merged = org.merge(
        ss[["organization_id", "card_created_at", "first_topup_at"]],
        on="organization_id",
        how="left"
    )


    no_card = merged[
        merged["card_created_at"].isna() |
        (merged["card_created_at"].astype(str).str.strip() == "")
    ].copy()

    desired_cols = ["이름", "이메일", "URL", "organization_id"]
    show_cols = [c for c in desired_cols if c in no_card.columns]
    if "organization_id" not in show_cols:
        show_cols.append("organization_id")

    result = no_card[show_cols].copy().rename(columns={"organization_id": "id"})

    st.success(f"카드 미등록 기관 {len(result)}건 발견")
    st.dataframe(result, use_container_width=True)

    csv_bytes = result.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="📥 카드미등록 CSV 다운로드",
        data=csv_bytes,
        file_name=f"{download_name}.csv",
        mime="text/csv"
    )

# -------------------------
# CSV 결과로 일괄 처리 버튼
# -------------------------
st.subheader("🚀 (CSV 결과) 일괄 전송")

dry_run = st.checkbox("드라이런(실제 전송 안 함)", value=False)
treat_409_as_ok_bulk = st.checkbox("일괄에서도 409(이미 할당됨) 성공 처리", value=True)

if st.button("📩 일괄: 구독자 추가 → 그룹 할당(assign)", use_container_width=True):
    if result is None or len(result) == 0:
        st.error("먼저 CSV를 업로드해서 카드미등록 결과를 만들어줘.")
        st.stop()
    if not list_id.strip():
        st.error("주소록 ID(listId)를 입력해줘.")
        st.stop()
    if group_id is None:
        st.error("그룹 ID(groupId)를 정수로 입력해줘.")
        st.stop()
    if not STIBEE_ACCESS_TOKEN:
        st.error("코드 상단 STIBEE_ACCESS_TOKEN에 실제 토큰을 넣어줘.")
        st.stop()

    # 필요한 컬럼 체크
    for needed in ["이메일", "이름"]:
        if needed not in result.columns:
            st.error(f"카드미등록 결과에 '{needed}' 컬럼이 없어. (현재 컬럼: {list(result.columns)})")
            st.stop()

    st.info(
        f"전송 대상: {len(result)}명 / listId={list_id.strip()} / groupId={group_id} / "
        f"org_url_key='{org_url_field_key.strip()}' / dry_run={dry_run}"
    )

    ok, fail = 0, 0
    success_emails = []
    fail_rows = []

    for _, row in result.iterrows():
        email = str(row.get("이메일", "")).strip()
        name  = str(row.get("이름", "")).strip()
        url_val = str(row.get("URL", "")).strip()

        if not email:
            fail += 1
            fail_rows.append({"email": email, "stage": "validate", "reason": "email empty"})
            continue

        if dry_run:
            ok += 1
            continue

        # 1) 구독자 추가/업데이트 (✅ url이 아니라 org_url_key로만 전송)
        s_status, s_data = add_or_update_subscriber(
            list_id=list_id.strip(),
            email=email,
            name=name,
            org_url=url_val,
            org_url_key=org_url_field_key.strip(),  # 비워두면 URL 전송 자체 안 함
        )
        if not (200 <= s_status < 300):
            fail += 1
            fail_rows.append({"email": email, "stage": "add_subscriber", "status": s_status, "response": s_data})
            continue

        # 2) 그룹 할당(assign)
        a_status, a_data = assign_subscriber_to_group(list_id.strip(), group_id, email)

        if 200 <= a_status < 300 or (treat_409_as_ok_bulk and a_status == 409):
            ok += 1
            success_emails.append(email)

        else:
            fail += 1
            fail_rows.append({"email": email, "stage": "assign", "status": a_status, "response": a_data})

    # -----------------------------
    # 오늘 이메일 발송한 기관 개수 반영
    # -----------------------------
    stats["emailed"] = int(stats.get("emailed", 0)) + len(success_emails)
    st.success(f"완료! 성공 {ok} / 실패 {fail}")

    if fail_rows:
        st.warning("실패 목록(상위 100개):")
        df_fail = pd.DataFrame(fail_rows).head(100)
        st.dataframe(df_fail, use_container_width=True)

        # InvalidSubscriberVar 힌트가 있는 경우 추가 안내
        sample = None
        for r in fail_rows:
            if isinstance(r.get("response"), dict) and r["response"].get("code") == "Errors.List.InvalidSubscriberVar":
                sample = r["response"]
                break
        if sample:
            show_invalid_var_help(sample)

        st.caption("실패 response 메시지로 (listId/groupId/필드 key/권한) 문제를 확인할 수 있어.")