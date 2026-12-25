"""K-SpecHub 실무 가이드 (/guides/*) — 사람이 읽는 심층 해설 콘텐츠.

모든 수치는 `data/items.json`(2026-12-25 21:42 KST 수집, 447건)에서 실측한 값만 사용한다.
카탈로그에 없는 인증 여부·지원금액·사례는 지어내지 않고 "카탈로그에 기록 없음(not_published)"으로
명시한다. AI용 표면(.md · /mcp · /llms.txt)과 분리된 사람용 HTML 페이지다.
"""

from __future__ import annotations

from typing import Any

SITE_UPDATED_AT = "2026-12-25"

GUIDES: list[dict[str, Any]] = [
    {
        "slug": "mccb-vs-elcb-selection",
        "title": "MCCB(배선용차단기) vs ELB(누전차단기) 선정 기준 — 카탈로그 138개 실측 비교",
        "h1": "MCCB(배선용차단기)와 ELB(누전차단기) 선정 기준 — 카탈로그 138개 품목 실측",
        "description": "배선용차단기(MCCB)와 누전차단기(ELB)의 역할 차이, 20A·2.5kA 동일 조건 가격 비교, 차단용량·극수·정격감도전류 선정 체크리스트를 K-SpecHub 실측 데이터로 정리한 가이드.",
        "summary": (
            "K-SpecHub 차단기 카테고리 138개 품목(배선용차단기 MCCB 65개 · 누전차단기 ELB 73개)을 기준으로 "
            "두 차단기의 역할 차이와 선정 순서를 정리했습니다. 20A·2.5kA 조건에서 MCCB 최저가는 2,640원, "
            "ELB 최저가는 5,060원으로 약 1.9배 차이가 났고, 차단용량(kA)은 138개 중 37개만 값이 표기되어 "
            "있어 원문 확인이 필수입니다."
        ),
        "updated_at": SITE_UPDATED_AT,
        "related_categories": ["circuit-breaker"],
        "related_items": [
            "kspec:kr:breaker:sangdo-sib-32-20a",
            "kspec:kr:breaker:sangdo-sie-32-20a-2p",
            "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p",
        ],
        "body_html": r"""
<h2>1. 먼저 역할이 다릅니다</h2>
<p><strong>배선용차단기(MCCB)</strong>는 과전류와 단락으로부터 전선과 설비를 보호하는 차단기이고,
<strong>누전차단기(ELB · ELCB)</strong>는 여기에 누전(지락) 검출 기능을 더한 차단기입니다.
시중에 유통되는 누전차단기 대부분은 과전류 트립 요소를 함께 갖춘 겸용형이므로, "누전차단기 하나면 배선용차단기 역할까지 다 한다"고
생각하기 쉽지만 두 제품은 보호 목적과 가격대가 다릅니다. 아래 수치는 K-SpecHub 차단기 카테고리
<a href="{{ base }}/compare/circuit-breaker">차단기 비교표</a>를 2026-12-25 기준으로 집계한 실측값입니다.</p>

<h2>2. 카탈로그 실측 현황</h2>
<ul>
  <li>전체 차단기 품목: <strong>138개</strong> — 배선용차단기(MCCB) 65개, 누전차단기(ELB) 73개</li>
  <li>브랜드 분포: LS일렉트릭 77 · 서울산전 19 · 진흥전기 14 · 슈나이더일렉트릭 9 · 상도일렉트릭 8 · 미쓰비시전기 8 · HD현대일렉트릭 2 · 우앤이 1</li>
  <li>가격대(오퍼의 VAT 포함 환산 최저가 기준): 최저 2,640원 ~ 최고 1,530,100원, 중간값 37,950원</li>
  <li>신뢰등급: 138개 모두 C(공개 상품페이지 사실 추출)이며, 판매처는 스피드몰 136개 · 아이마켓 3개 · 영스엠알오 1개 · 투에스케이(2SK) 1개 · 풍림몰 1개</li>
</ul>
<p>같은 "차단기"라도 20A 소형 가정용과 400A 프레임 산업용은 가격이 수백 배 차이 납니다.
따라서 평균 가격보다 <strong>정격전류(A)·극수(P)·차단용량(kA)</strong>이 같은 제품끼리 비교해야 합니다.</p>

<h2>3. 동일 조건(20A · 2.5kA · 2P) 실측 가격 비교</h2>
<table>
  <thead><tr><th>구분</th><th>품목</th><th>정규 규격</th><th>최저가(VAT 포함 환산)</th><th>판매처</th></tr></thead>
  <tbody>
    <tr><td>MCCB</td><td>상도일렉트릭 배선용차단기 SIB-32</td><td>20A 2.5kA</td><td>2,640원</td><td>스피드몰</td></tr>
    <tr><td>MCCB</td><td>진흥전기 배선용차단기 JSB-2022S</td><td>20A 2.5kA</td><td>4,037원</td><td>스피드몰</td></tr>
    <tr><td>ELB</td><td>상도일렉트릭 누전차단기 SIE-32 2P</td><td>20A 2.5kA 2P</td><td>5,060원</td><td>스피드몰</td></tr>
    <tr><td>ELB</td><td>진흥전기 누전차단기 JER-E2S</td><td>20A 2.5kA</td><td>5,830원</td><td>스피드몰</td></tr>
    <tr><td>ELB</td><td>진흥전기 누전차단기 JEB-E2S 2P2E</td><td>20A 2.5kA 2P</td><td>5,850원</td><td>영스엠알오 (아이마켓 6,700원 VAT 별도 → 7,370원)</td></tr>
    <tr><td>ELB</td><td>서울산전 누전차단기 SCH-32 2P</td><td>20A 2.5kA 2P</td><td>5,940원</td><td>스피드몰 (아이마켓 6,100원 VAT 별도 → 6,710원)</td></tr>
    <tr><td>ELB</td><td>서울산전 누전차단기 SEH-32 2P</td><td>20A 2.5kA 2P</td><td>7,040원</td><td>스피드몰 (아이마켓 7,200원 VAT 별도 → 7,920원)</td></tr>
    <tr><td>ELB</td><td>LS일렉트릭 누전차단기 32GRhS 2P</td><td>20A 2.5kA 2P</td><td>15,400원</td><td>스피드몰</td></tr>
  </tbody>
</table>
<p>같은 20A · 2.5kA 조건에서 가장 저렴한 MCCB(2,640원)와 ELB(5,060원)를 비교하면 ELB가 약 1.9배 비쌉니다.
다만 브랜드가 같아도 모델 계열(프레임·부속)에 따라 LS일렉트릭 32GRhS(15,400원)처럼 가격이 3배 가까이 높아지므로,
최저가만 보고 고르면 안 됩니다.</p>

<h2>4. 차단용량(kA)과 극수(P) — 비어 있는 값에 주의</h2>
<p>카탈로그 138개 중 <code>breaking_capacity_ka</code>(차단용량)가 값으로 기록된 품목은 <strong>37개</strong>뿐이고
101개는 <code>not_published</code>(원문 미표기)입니다. 값이 있는 37개의 분포는 2.5kA 18개 · 5kA 8개 · 1.5kA 6개 ·
10kA 3개 · 35kA 1개 · 100kA 1개입니다. 예를 들어 LS일렉트릭 32GRc 20A 2P는 1.5kA 15,400원,
진흥전기 JEB-52P 30A는 5kA 16,093원, LS일렉트릭 EBH54C 50A 4P는 100kA 183,700원으로,
차단용량이 커질수록 가격이 크게 올라갑니다.</p>
<p>극수는 2P 48개 · 3P 51개 · 4P 10개 · 1P 2개 · 미표기 27개입니다. 단상 2선이면 2P, 삼상이면 3P 또는 4P(중성선 포함)가
기본이지만, <strong>미표기 27개는 판매 페이지에 극수가 적혀 있지 않다는 뜻</strong>이므로 주문 전 모델명으로 확인해야 합니다.
상도일렉트릭 SIB-32(20A 2.5kA, 2,640원)처럼 모델은 특정되어도 극수가 기록되지 않은 경우가 있습니다.</p>

<h2>5. 누전 감도(정격감도전류)는 12개만 표기</h2>
<p>누전차단기 73개 가운데 정격감도전류(<code>sensitivity_ma</code>)가 기록된 품목은 12개입니다.
15mA는 상도일렉트릭 ELPC-1 15A(42,900원), 30mA는 LS일렉트릭 32GRhS 20A(15,400원)와 EBS32FB 20A 2P(37,400원),
50mA는 LS일렉트릭 EBE52FB 40A 2P(42,900원) 등입니다. 인체 감전 보호를 노리는 경우와 설비 누설 전류 차단을 노리는 경우
필요한 감도가 다르므로, 도면·현장 조건에 맞는 감도를 먼저 정하고 나서 가격을 비교하는 순서가 맞습니다.
구체적인 적용 기준은 현장 설계도서와 한국전기설비규정(KEC), 제조사 기술자료를 확인하세요.</p>

<h2>6. 선정 체크리스트</h2>
<ol>
  <li><strong>부하 정격전류와 전선 굵기</strong> 확인 → 차단기 정격전류(A) 결정</li>
  <li><strong>설치 지점 단락전류</strong> 확인 → 차단용량(kA) 결정 (2.5kA · 5kA · 10kA 등)</li>
  <li><strong>극수(1P·2P·3P·4P)</strong>와 프레임(AF, 예: 30·50·100·125A) 확인</li>
  <li><strong>누전 보호 필요 여부</strong>와 정격감도전류(mA) 결정</li>
  <li><strong>분전반 내 기존 차단기와 동일 시리즈/브랜드</strong>인지 확인(부속·핸들 호환)</li>
  <li><strong>VAT 조건</strong> 확인 — 차단기 오퍼 142건 중 VAT 별도 3건(아이마켓), VAT 미표기 3건</li>
</ol>
<p>가격은 공개 판매 페이지의 표시가이며 확인 시각(2026-12-25) 이후 변할 수 있습니다. 개별 품목의 출처·검증시각·확인 불가 사유는
<a href="{{ base }}/compare/circuit-breaker">차단기 비교표</a>에서 품목을 눌러 확인할 수 있습니다.</p>

<h2>자주 묻는 질문</h2>
<p><strong>Q. 누전차단기 하나로 배선용차단기 역할까지 할 수 있나요?</strong><br>
A. 과전류 겸용형 누전차단기라면 두 보호 기능을 함께 기대할 수 있지만, 가격은 같은 정격의 MCCB보다 높습니다.
보호 범위·정격전류·차단용량은 모델별로 다르므로 기술자료로 확인하세요.</p>
<p><strong>Q. 차단용량이 표기되지 않은 품목은 살 수 없나요?</strong><br>
A. 카탈로그에 값이 없다는 것은 판매 페이지에 적혀 있지 않다는 뜻일 뿐입니다. 판매처 페이지나 제조사 카탈로그에서
차단용량을 확인한 뒤 구매하세요. K-SpecHub는 확인되지 않은 값을 채워 넣지 않습니다.</p>
""",
    },
    {
        "slug": "cv-fcv-tfrcv-cable-guide",
        "title": "CV vs F-CV vs TFR-CV 난연 케이블 차이 — 2.5SQ 1m 단가 실측으로 비교",
        "h1": "CV·F-CV·TFR-CV 난연 케이블 차이와 2.5SQ 1m 단가 비교",
        "description": "CV·F-CV·TFR-CV 케이블의 절연·시스 및 용도 차이, K-SpecHub에 실측된 2.5SQ 1C~4C 1m 단가, VAT 별도 표시가와 포함 환산 최저가의 차이를 정리한 가이드.",
        "summary": (
            "K-SpecHub 전선·케이블 카테고리에는 2026-12-25 기준 2.5SQ 1C~4C 품목 8개가 등록되어 있고, "
            "이는 TFR-CV 4개와 F-CV 4개입니다. 카탈로그에는 'CV' 단독 표기 품목이 아직 없습니다. "
            "2.5SQ 1C 1m 기준 TFR-CV 최저 1,000원(VAT 미표기), F-CV 최저 1,468원(VAT 미표기)이며 "
            "4C는 VAT 별도 표기가 있어 표시가와 포함 환산 최저가가 달라집니다."
        ),
        "updated_at": SITE_UPDATED_AT,
        "related_categories": ["cable"],
        "related_items": [
            "kspec:kr:cable:tfr-cv-2_5sq-4c-1m",
            "kspec:kr:cable:ls-cable-f-cv-2_5sq-4c-1m",
        ],
        "body_html": r"""
<h2>1. 이름의 차이를 먼저 이해하기</h2>
<p>전력케이블 모델명의 앞글자는 절연·시스 재료와 용도를 나타냅니다. 일반적으로 <strong>CV</strong>는 가교폴리에틸렌(XLPE)으로
절연하고 비닐(PVC)로 시스(외피)를 씌운 0.6/1kV 전력케이블을 가리킵니다. 여기에 난연 성능을 더한 제품이
<strong>F-CV</strong>(Flame retardant CV)이고, 케이블 트레이 포설용으로 규격화된 난연 제품이
<strong>TFR-CV</strong>(Tray Flame Retardant CV)입니다. 즉 세 이름은 "절연 방식이 전혀 다른 별개 제품"이라기보다
<strong>시스의 난연 성능과 포설 용도</strong>가 달라지는 계열입니다.</p>
<p>현장에서 말하는 "CV 전선"이 F-CV나 TFR-CV를 함께 가리키는 경우도 많으니, 발주서에는 반드시
<strong>모델명(예: TFR-CV 2.5SQ × 4C)</strong>과 <strong>난연 여부·포설 방법</strong>을 함께 적는 것이 안전합니다.</p>

<h2>2. K-SpecHub 카탈로그에 실제로 있는 것</h2>
<p>2026-12-25 기준 전선·케이블 카테고리(<a href="{{ base }}/compare/cable">전선·케이블 비교표</a>)에는
2.5SQ · 1m 단가 기준 품목 8개가 있습니다. 구성은 <strong>TFR-CV 4개(1C·2C·3C·4C)</strong>와
<strong>F-CV 4개(1C·2C·3C·4C, LS전선, 0.6/1kV)</strong>이며, <strong>'CV' 단독 표기 품목은 현재 없습니다.</strong>
TFR-CV 4개 품목에는 사용전압(<code>voltage_rating_kv</code>) 속성이 기록되어 있지 않아, 카탈로그만으로 0.6/1kV 여부를
단정할 수 없습니다. 원문 판매 페이지에서 확인해야 합니다.</p>

<h2>3. 2.5SQ 1m 단가 실측표</h2>
<table>
  <thead><tr><th>종류</th><th>심수</th><th>판매처</th><th>표시가</th><th>VAT 조건</th><th>최저가 비교</th></tr></thead>
  <tbody>
    <tr><td>TFR-CV</td><td>1C</td><td>코아프</td><td>1,000원</td><td>미표기</td><td>1,000원</td></tr>
    <tr><td>TFR-CV</td><td>2C</td><td>코아프</td><td>1,900원</td><td>미표기</td><td>1,900원</td></tr>
    <tr><td>TFR-CV</td><td>3C</td><td>코아프</td><td>2,500원</td><td>미표기</td><td>2,500원</td></tr>
    <tr><td>TFR-CV</td><td>4C</td><td>ICBANQ 2,500원 · 코아프 3,100원 · 한진엘이 3,710원</td><td>2,500원~3,710원</td><td>ICBANQ VAT 별도(→2,750원), 나머지 미표기</td><td>2,750원(VAT 포함 환산)</td></tr>
    <tr><td>F-CV (LS전선)</td><td>1C</td><td>세진케이블</td><td>1,468원</td><td>미표기</td><td>1,468원</td></tr>
    <tr><td>F-CV (LS전선)</td><td>2C</td><td>세진케이블</td><td>3,021원</td><td>미표기</td><td>3,021원</td></tr>
    <tr><td>F-CV (LS전선)</td><td>3C</td><td>세진케이블</td><td>4,067원</td><td>미표기</td><td>4,067원</td></tr>
    <tr><td>F-CV (LS전선)</td><td>4C</td><td>세진케이블</td><td>5,245원</td><td>미표기</td><td>5,245원</td></tr>
  </tbody>
</table>
<p>표에서 눈여겨볼 점은 세 가지입니다.</p>
<ol>
  <li><strong>표시가와 VAT 포함 환산 최저가가 다른 품목이 있습니다.</strong> TFR-CV 4C는 ICBANQ가 2,500원(VAT 별도)으로
  표시되어 있어 10%를 더한 <strong>2,750원</strong>이 VAT 포함 환산 최저가가 됩니다. 표시가만 보면 2,500원,
  비교표 기준으로는 2,750원인 것입니다.</li>
  <li><strong>심수가 늘어날 때 가격은 비례 이상으로 오릅니다.</strong> TFR-CV(코아프)는 1C 1,000원 → 2C 1,900원 →
  3C 2,500원 → 4C 3,100원으로, 4C가 1C의 3.1배입니다. F-CV(세진케이블)는 1C 1,468원 → 4C 5,245원으로 3.57배입니다.
  도체가 여러 가닥 들어가고 시스 지름도 커지기 때문입니다.</li>
  <li><strong>같은 4C라도 판매처에 따라 2,500원~3,710원</strong>으로 차이가 납니다. 1m당 단가이므로 절단 길이를 곱해
  총액을 비교해야 합니다.</li>
</ol>

<h2>4. "F-CV가 TFR-CV보다 비싸다"고 단정할 수 없는 이유</h2>
<p>위 표에서 TFR-CV 1C는 1,000원, F-CV 1C는 1,468원으로 F-CV가 약 47% 비쌉니다. 4C는 2,750원(VAT 포함 환산) 대
5,245원으로 차이가 더 커 보입니다. 그러나 카탈로그의 TFR-CV는 코아프·ICBANQ·한진엘이, F-CV는 세진케이블(LS전선)에서만
수집되어 <strong>제품 종류의 차이와 판매처·브랜드의 차이가 섞여 있습니다.</strong> 같은 판매처·같은 브랜드의 두 제품을
나란히 비교한 데이터가 아니므로, 이 차이를 "난연 등급 프리미엄"으로 해석하면 안 됩니다. 견적을 받을 때는
① 같은 브랜드 ② 같은 심수·단면적 ③ 같은 사용전압 ④ 같은 VAT 조건으로 맞춰 요청하세요.</p>

<h2>5. 발주 전 체크리스트</h2>
<ol>
  <li><strong>용도</strong>: 케이블 트레이 포설인지, 배관·직매인지 확인 (트레이용은 TFR-CV 계열이 일반적)</li>
  <li><strong>난연 성능</strong>: 요구되는 난연 등급과 시험 성적을 판매처에 문의 — K-SpecHub 카탈로그는 난연 등급 수치를 수집하지 않습니다</li>
  <li><strong>사용전압</strong>: F-CV 품목은 0.6/1kV로 기록, TFR-CV는 카탈로그에 미기록 → 원문 확인</li>
  <li><strong>단면적·심수</strong>: 2.5SQ × (1C~4C), 중성선·접지선 포함 여부</li>
  <li><strong>VAT 조건</strong>: VAT 별도 표시가(×1.1)와 미표기 표시가를 구분</li>
  <li><strong>절단 판매 조건</strong>: 1m 단가는 기준 단가이며, 최소 주문 길이·절단 단위에 따라 총액이 달라질 수 있음</li>
</ol>
<p>개별 품목의 판매처·출처 URL·확인 시각은 <a href="{{ base }}/compare/cable">전선·케이블 비교표</a>에서 확인할 수 있습니다.
신선도 기준은 7일이며, 확인 시각이 오래된 항목에는 <code>stale</code> 표시가 붙습니다.</p>

<h2>자주 묻는 질문</h2>
<p><strong>Q. CV와 F-CV는 무엇이 다른가요?</strong><br>
A. CV는 가교폴리에틸렌 절연·비닐 시스의 0.6/1kV 전력케이블이고, F-CV는 여기에 난연 성능을 부여한 제품입니다.
난연 규격의 구체적인 시험 항목·등급은 제조사 기술자료와 판매 페이지에서 확인하세요.</p>
<p><strong>Q. 1m 단가가 가장 싼 2,500원(TFR-CV 4C ICBANQ)을 기준으로 견적하면 되나요?</strong><br>
A. ICBANQ 2,500원은 VAT 별도 표시가입니다. VAT 포함 환산은 2,750원이며, 코아프 3,100원·한진엘이 3,710원은
VAT 미표기입니다. 세 판매처 모두 VAT 조건이 다르므로 견적서에 VAT 포함 여부를 명시해 달라고 요청하세요.</p>
""",
    },
    {
        "slug": "kc-certification-vat-price-guide",
        "title": "KS·KC 인증 확인법과 부가세 포함 단가 비교 기준 — 오퍼 425건 실측",
        "h1": "KS·KC 인증 및 부가세(VAT) 포함 단가 비교 기준",
        "description": "K-SpecHub 오퍼 425건의 VAT 조건(포함 351·별도 8·미표기 66) 실측과, KC·KS 인증 정보가 카탈로그에 모두 not_published로 기록된 이유, 공정한 단가 비교 5원칙을 정리한 가이드.",
        "summary": (
            "K-SpecHub의 유가 품목 418개는 모두 인증(KC 등) 정보가 <code>not_published</code>로 기록되어 있어 "
            "어떤 품목에도 'KC 인증됨'이라고 표시하지 않습니다. 오퍼 425건의 VAT 조건은 포함 351건(82.6%) · "
            "별도 8건(1.9%) · 미표기 66건(15.5%)이며, VAT 별도 표시가는 ×1.1 환산값을 함께 계산하지만 "
            "미표기는 추정하지 않고 비워 둡니다."
        ),
        "updated_at": SITE_UPDATED_AT,
        "related_categories": ["circuit-breaker", "cable", "terminal-block", "distribution-panel"],
        "related_items": [
            "kspec:kr:terminal:boyoung-20a-20p",
            "kspec:kr:cable:tfr-cv-2_5sq-4c-1m",
            "kspec:kr:panel:yonggwang-yk-dist-s",
        ],
        "body_html": r"""
<h2>1. 인증(KC·KS) 정보는 카탈로그에 없습니다 — 지어내지 않습니다</h2>
<p>K-SpecHub는 2026-12-25 기준 전체 447건 중 판매 단가가 있는 <strong>418개 품목</strong>의
<code>certifications</code> 필드를 전부 <code>not_published: 인증(KC 등) 정보 표기 없음</code>으로 기록하고 있습니다.
수집한 공개 판매 페이지에 인증 정보가 표기되어 있지 않았기 때문이며, <strong>어떤 품목에도 "KC 인증" 또는 "KS 인증"이라고
표시하지 않습니다.</strong> 인증 번호나 인증 등급을 카탈로그 수치로 인용하지 마세요.</p>
<p>참고로 <strong>KS</strong>는 한국산업표준(자율 인증)이고 <strong>KC</strong>는 국가통합인증마크(안전·품질 등 법정 의무인증 대상)로
성격이 다릅니다. 품목마다 의무인증 적용 여부가 다르므로 "전기자재는 전부 KC 대상"이라고 단정할 수 없습니다.
구매 전 확인 방법은 다음과 같습니다.</p>
<ol>
  <li><strong>제품·포장 라벨의 KC 마크와 인증번호</strong> 확인</li>
  <li>국가기술표준원 <strong>제품안전정보센터(KC 인증정보 조회)</strong>에서 모델명·인증번호 대조</li>
  <li>판매처·제조사에 <strong>인증서 사본·시험 성적서</strong> 요청 — K-SpecHub의 견적 요청서 초안(<code>prepare_rfq</code>)도
  추가 요청 항목에 "인증(KC 등) 확인서"를 포함합니다</li>
  <li>KS 인증 제품이면 한국표준협회 KS 인증 조회에서 인증 범위 확인</li>
</ol>
<p>가격 비교표에서 인증이 표시되지 않은 두 제품을 나란히 놓을 때는 <strong>"인증 조건이 같다는 확인 없이 가격만 비교한 것"</strong>으로
읽어야 합니다.</p>

<h2>2. VAT 조건 실측 — 425건 중 66건은 VAT를 알 수 없습니다</h2>
<p>2026-12-25 기준 카탈로그의 전체 오퍼 425건을 집계하면 다음과 같습니다.</p>
<table>
  <thead><tr><th>VAT 조건</th><th>건수</th><th>비율</th><th>K-SpecHub 표시</th></tr></thead>
  <tbody>
    <tr><td>VAT 포함 (<code>vat_included=true</code>)</td><td>351건</td><td>82.6%</td><td>표시가 그대로 비교</td></tr>
    <tr><td>VAT 별도 (<code>vat_included=false</code>)</td><td>8건</td><td>1.9%</td><td>×1.1 환산가(<code>price_krw_vat_incl</code>)를 함께 계산</td></tr>
    <tr><td>VAT 미표기 (<code>vat_included=null</code>)</td><td>66건</td><td>15.5%</td><td>환산하지 않고 "VAT 미표기"로 표시</td></tr>
  </tbody>
</table>
<p>VAT 미표기 66건의 카테고리별 분포는 릴레이·타이머 22건, 전자접촉기 14건, SMPS 12건, 전선·케이블 9건, 분전반 4건,
차단기 3건, 단자대 2건입니다. VAT 별도 8건은 아이마켓의 차단기 3건, ICBANQ의 TFR-CV 4C 1건,
보영전기 단자대 3건, 아이마켓의 전오전기 단자대 1건입니다.</p>

<h2>3. VAT 별도 표시가가 실제 단가를 바꾸는 예</h2>
<table>
  <thead><tr><th>품목</th><th>판매처</th><th>표시가</th><th>VAT 조건</th><th>VAT 포함 환산</th></tr></thead>
  <tbody>
    <tr><td>서울산전 누전차단기 SCH-32 20A 2.5kA 2P</td><td>아이마켓</td><td>6,100원</td><td>별도</td><td>6,710원</td></tr>
    <tr><td>진흥전기 누전차단기 JEB-E2S 20A 2.5kA 2P2E</td><td>아이마켓</td><td>6,700원</td><td>별도</td><td>7,370원</td></tr>
    <tr><td>TFR-CV 2.5SQ × 4C 1m</td><td>ICBANQ</td><td>2,500원</td><td>별도</td><td>2,750원</td></tr>
    <tr><td>보영전기 고정식 단자대 20A 10P / 15P / 20P</td><td>보영전기</td><td>1,870원 / 3,260원 / 4,190원</td><td>별도</td><td>2,057원 / 3,586원 / 4,609원</td></tr>
    <tr><td>전오전기 터미널 블록 JOTB-20-20 20A 20P</td><td>아이마켓</td><td>7,000원</td><td>별도</td><td>7,700원</td></tr>
  </tbody>
</table>
<p>예를 들어 단자대 20A 20P는 <strong>보영전기 4,190원(VAT 별도 → 환산 4,609원)</strong>, 동아뉴텍 6,450원(VAT 미표기),
전오전기 6,240원(일렉솔루션, VAT 미표기) / 7,000원(아이마켓, VAT 별도 → 7,700원)으로 표시됩니다.
VAT 포함 환산 기준으로는 보영전기가 가장 낮지만, "VAT 미표기" 6,450원·6,240원이 VAT 포함인지 별도인지 모르므로
완전한 동일 조건 비교는 아닙니다. 견적서에 "VAT 포함/별도"를 반드시 받아 확정해야 합니다.</p>

<h2>4. 가격유형(price_type)도 맞춰야 합니다</h2>
<p>같은 숫자라도 가격의 성격이 다르면 비교 대상이 아닙니다. 카탈로그는 다음 가격유형을 구분합니다.</p>
<ul>
  <li><strong>민간 소매 표시가(retail_listed)</strong>: 대부분의 차단기·전선·SMPS·단자대</li>
  <li><strong>다수공급자계약(MAS)·제3자단가계약(g2b_*)</strong>: 나라장터 계약단가 — 분전반 20회로 3개 품목은 모두 이 유형입니다
  (용광전기 2,139,373원 · 세진이엘이시 2,304,673원은 MAS, 한국이엔씨 HK-DIST-250A20E 3,483,900원은 제3자단가계약, 모두 VAT 미표기).</li>
</ul>
<p>분전반 카테고리에는 HSBOX 경제형 분전함 ES203020(200×300×200mm) 88,000원(민간 소매 표시가, VAT 미표기)도 있습니다.
그러나 크기·회로 수가 다른 소형 함이므로 20회로 분전반 3개 품목과 나란히 "싸다/비싸다"를 말할 수 없습니다.</p>

<h2>5. 공정한 단가 비교 5원칙</h2>
<ol>
  <li><strong>가격유형 맞추기</strong> — 소매 표시가와 나라장터 계약단가를 섞지 않기</li>
  <li><strong>VAT 조건 맞추기</strong> — 별도 표시가는 ×1.1, 미표기는 추정하지 않고 "미확인"으로 남기기</li>
  <li><strong>단위 맞추기</strong> — EA · M · 면 등 단위와 1m당·1개당 기준 확인</li>
  <li><strong>MOQ·운송비 확인</strong> — 카탈로그 대부분은 MOQ·운송비·납기가 표기되지 않음(<code>null_reason</code>)</li>
  <li><strong>확인 시각(verified_at) 확인</strong> — 차단기·전선은 7일, 카테고리별 신선도 기준을 지나면 <code>stale</code> 표시</li>
</ol>
<p>K-SpecHub는 원문에서 확인한 값만 채우고, 값이 없으면 0이 아니라 <code>null_reason</code>으로 사유를 남깁니다.
이 원칙을 알고 비교표를 보면 "빈칸"을 잘못 해석하지 않게 됩니다.</p>

<h2>자주 묻는 질문</h2>
<p><strong>Q. 카탈로그에서 "KC 인증"이라고 적힌 제품은 없나요?</strong><br>
A. 없습니다. 418개 유가 품목 모두 <code>certifications</code>가 <code>not_published</code>입니다. 인증은 판매처 원문이나
제품안전정보센터 조회·인증서 사본으로 확인하세요.</p>
<p><strong>Q. VAT 미표기 가격은 VAT 포함으로 봐도 되나요?</strong><br>
A. 아닙니다. K-SpecHub는 VAT 미표기 오퍼를 포함가로 단정하지 않고 환산도 하지 않습니다. 구매 전 판매처에 VAT 포함 여부를
확인하세요.</p>
""",
    },
    {
        "slug": "smps-capacity-safety-margin-guide",
        "title": "SMPS 용량 산정 및 안전율 가이드 — 12개 품목 와트당 단가 실측",
        "h1": "SMPS 용량 산정과 안전율 — 카탈로그 12개 품목 실측",
        "description": "SMPS 필요 용량 계산식과 20~30% 안전율 적용, K-SpecHub SMPS 12개 품목의 출력 전압·전류별 가격과 와트당 단가(805원/W~291원/W) 실측, 선정 체크리스트를 정리한 가이드.",
        "summary": (
            "K-SpecHub SMPS 카테고리 12개 품목(삼원액트 PSR 10개, 알씨파워 1개, MPS 48V 어댑터 1개)을 기준으로 "
            "부하 합계 × 1.2~1.3 안전율로 용량을 정하는 방법을 정리했습니다. 24V·1A 24W 모델은 19,320원(805원/W), "
            "24V·10A 240W 모델은 69,930원(291원/W)으로 와트당 단가가 2.8배 차이 납니다."
        ),
        "updated_at": SITE_UPDATED_AT,
        "related_categories": ["smps"],
        "related_items": [
            "kspec:kr:smps:samwon-act-psr020-24",
            "kspec:kr:smps:samwon-act-psr240-24",
            "kspec:kr:smps:samwon-act-psr480-24",
        ],
        "body_html": r"""
<h2>1. SMPS 용량은 "부하 합계 × 안전율"로 정합니다</h2>
<p>SMPS(스위칭모드전원장치)는 24V·12V·5V처럼 낮은 직류 전압을 만드는 전원 장치입니다. 용량을 고를 때 가장 흔한 실수는
부하의 정격 전류를 그대로 합쳐서 딱 맞는 용량을 고르는 것입니다. 실제로는 다음 순서로 계산합니다.</p>
<ol>
  <li><strong>부하 합계(W)</strong> = Σ(부하 정격전류 A × 동작전압 V). 동시에 켜지지 않는 부하가 있으면 동시 사용률을 반영합니다.</li>
  <li><strong>안전율</strong>을 곱합니다. 일반적으로 <strong>20~30%(×1.2~1.3)</strong>의 여유를 둡니다. SMPS가 정격의 80~90% 이내에서
  오래 동작하도록 하기 위해서입니다.</li>
  <li>필요 용량(W)보다 <strong>정격 출력이 큰 모델</strong>을 고르고, 같은 와트수라도 출력 전압·전류가 맞는지 확인합니다.</li>
  <li>돌입전류(inrush)가 큰 부하, 주변 온도가 높은 함체, 밀폐 공간에서는 <strong>추가 여유(디레이팅)</strong>를 둡니다.</li>
</ol>
<p>예를 들어 24V 부하 두 개가 각각 1.5A라면 합계는 3A × 24V = 72W입니다. 여기에 30%를 더하면 93.6W이므로
60W 모델(PSR060-24, 24V 2.5A)으로는 부족하고 120W 모델(PSR120-24, 24V 5A)이 후보가 됩니다. 12V 4A(48W) 부하는
안전율 30%를 적용하면 62.4W가 되어 60W 모델(PSR060-12, 12V 5A)로는 아슬아슬하고 120W 모델(PSR120-12)이 안전합니다.
안전율을 적용하느냐에 따라 선택 모델과 가격이 달라지는 지점입니다.</p>

<h2>2. 카탈로그 12개 품목 실측</h2>
<p>2026-12-25 기준 <a href="{{ base }}/compare/smps">SMPS 비교표</a>에는 12개 품목이 있습니다.
모든 오퍼가 VAT 미표기(표시가만)이며 판매처는 쌍용TMS(삼원액트 10개), 알씨파워, MPS#Mall입니다.</p>
<table>
  <thead><tr><th>모델</th><th>출력</th><th>정격 출력</th><th>표시가</th><th>와트당 단가</th></tr></thead>
  <tbody>
    <tr><td>삼원액트 PSR020-24</td><td>24V 1A</td><td>24W</td><td>19,320원</td><td>805원/W</td></tr>
    <tr><td>삼원액트 PSR040-05</td><td>5V 6A</td><td>30W</td><td>22,810원</td><td>760원/W</td></tr>
    <tr><td>삼원액트 PSR040-12</td><td>12V 3.33A</td><td>40.8W</td><td>22,810원</td><td>559원/W</td></tr>
    <tr><td>삼원액트 PSR040-24</td><td>24V 1.7A</td><td>40.8W</td><td>22,810원</td><td>559원/W</td></tr>
    <tr><td>삼원액트 PSR060-12</td><td>12V 5A</td><td>60W</td><td>25,650원</td><td>428원/W</td></tr>
    <tr><td>삼원액트 PSR060-24</td><td>24V 2.5A</td><td>60W</td><td>25,650원</td><td>428원/W</td></tr>
    <tr><td>알씨파워 PSU-120W-24V-5A-XT60</td><td>24V 5A</td><td>120W</td><td>36,400원</td><td>303원/W</td></tr>
    <tr><td>삼원액트 PSR120-12</td><td>12V 10A</td><td>120W</td><td>41,850원</td><td>349원/W</td></tr>
    <tr><td>삼원액트 PSR120-24</td><td>24V 5A</td><td>120W</td><td>41,850원</td><td>349원/W</td></tr>
    <tr><td>삼원액트 PSR240-24</td><td>24V 10A</td><td>240W</td><td>69,930원</td><td>291원/W</td></tr>
    <tr><td>삼원액트 PSR480-24</td><td>24V 20A</td><td>480W</td><td>155,250원</td><td>323원/W</td></tr>
    <tr><td>MPS DC-48V-2A</td><td>48V 2A</td><td>48×2A=96W(계산값, 카탈로그 미기록)</td><td>25,000원</td><td>— (정격 W 미표기)</td></tr>
  </tbody>
</table>

<h2>3. 실측에서 보이는 세 가지 경향</h2>
<ol>
  <li><strong>같은 와트수는 전압이 달라도 가격이 같습니다.</strong> PSR040-12와 PSR040-24는 둘 다 22,810원,
  PSR060-12와 PSR060-24는 둘 다 25,650원, PSR120-12와 PSR120-24는 둘 다 41,850원입니다. 용량을 키울수록 와트당 단가는
  805원/W(24W) → 559원/W(40.8W) → 428원/W(60W) → 349원/W(120W) → 291원/W(240W)로 내려가고,
  <strong>480W에서는 323원/W로 다시 올라갑니다.</strong></li>
  <li><strong>5V 모델은 와트당 단가가 높습니다.</strong> PSR040-05(5V 6A 30W)는 760원/W로, 같은 가격의 40.8W 모델(559원/W)보다
  와트당 비쌉니다. 5V 부하가 적다면 12V/24V 모델이 유리할 수 있습니다.</li>
  <li><strong>알씨파워 120W 모델(36,400원, 303원/W)은 삼원액트 PSR120-24(41,850원)보다 5,450원 쌉니다.</strong>
  다만 알씨파워 제품은 XT60 커넥터가 있는 <strong>정전압 파워서플라이</strong>로 표기되어 있어, DIN 레일 설치·단자대 결선을
  전제로 하는 산업용 SMPS와 용도가 다를 수 있습니다. 모델명과 판매 페이지의 용도를 확인하세요.</li>
</ol>

<h2>4. 선정 체크리스트</h2>
<ol>
  <li><strong>입력 전압</strong>(AC 220V 등)과 <strong>출력 전압</strong>(5V·12V·24V·48V) 확인</li>
  <li><strong>부하 정격전류 합계 × 1.2~1.3</strong>으로 필요 용량 산정</li>
  <li><strong>정격 출력(W)과 출력 전류(A)</strong>가 계산값 이상인지 확인 — PSR020-24는 24V 1A 24W, PSR240-24는 24V 10A 240W</li>
  <li><strong>설치 방식</strong>: DIN 레일·나사 고정, 단자대 유무, XT60 같은 커넥터 타입</li>
  <li><strong>보호 기능</strong>: 과전류·과전압·단락 보호 표기 확인</li>
  <li><strong>인증(KC 등)</strong>: 카탈로그 12개 모두 인증 정보 <code>not_published</code> → 판매처에 인증서 사본 요청</li>
  <li><strong>VAT 조건</strong>: 12개 오퍼 모두 VAT 미표기 — 견적서에 포함/별도 명시 요청</li>
</ol>
<p>전체 목록과 판매처 원문 링크는 <a href="{{ base }}/compare/smps">SMPS 비교표</a>에서 확인할 수 있습니다.
MPS DC-48V-2A는 출력전력(W)이 카탈로그에 기록되어 있지 않아(<code>null_reason</code>) 48V×2A=96W라는 계산값과
표기값을 구분해 두었습니다.</p>

<h2>자주 묻는 질문</h2>
<p><strong>Q. "24V 5A면 120W"니까 부하 100W를 그대로 물려도 되나요?</strong><br>
A. 정격의 83% 수준이라 권장 여유(20~30%)에는 못 미칩니다. 100W 부하라면 안전율 30% 기준 130W가 필요하므로
다음 용량(240W 모델, PSR240-24 69,930원)이나 부하 분산을 검토하세요.</p>
<p><strong>Q. 와트당 단가가 가장 낮은 240W 모델을 항상 사면 되나요?</strong><br>
A. 아닙니다. 부하가 작을 때 큰 용량은 불필요한 지출이고, 효율·발열 조건도 달라집니다. 필요 용량을 먼저 계산한 뒤
같은 용량 안에서 가격을 비교하세요.</p>
""",
    },
    {
        "slug": "sme-energy-efficiency-subsidy-checklist",
        "title": "중소기업 고효율 설비·전력기금 지원사업 신청 체크리스트 — 공고 29건 기준",
        "h1": "중소기업 고효율 설비·전력기금 지원사업 신청 체크리스트",
        "description": "K-SpecHub에 접수 중인 정부·지자체 지원사업 공고 29건(접수중 27·접수예정 2)을 바탕으로, 중소기업 설비 지원 공고의 신청 자격·첨부서류·견적 비교·일정 체크리스트를 정리한 가이드.",
        "summary": (
            "2026-12-25 기준 K-SpecHub 지원사업 카테고리에는 공고 29건(접수중 27 · 접수예정 2)이 있습니다. "
            "이 중 '고효율 설비'나 '전력산업기반기금'을 직접 명시한 공고는 아직 없고, 설비·에너지·안전과 인접한 "
            "스마트공장 구축지원(2027-01-06 마감), 안전보건 상생협력(2027-01-06 마감), AI 기반 분산에너지 특화지역"
            "(2027-02-10 접수 시작) 공고가 확인됩니다. 29건 모두 지원금액은 공고문 원문에서 확인해야 합니다."
        ),
        "updated_at": SITE_UPDATED_AT,
        "related_categories": ["gov-support"],
        "related_items": [
            "kspec:kr:notice:bizinfo-pbln_000000000128526",
            "kspec:kr:notice:bizinfo-pbln_000000000128535",
            "kspec:kr:notice:bizinfo-pbln_000000000128540",
        ],
        "body_html": r"""
<h2>1. 먼저 솔직한 안내 — "고효율 설비·전력기금" 공고는 현재 카탈로그에 없습니다</h2>
<p>K-SpecHub는 기업마당(중소벤처기업부)과 K-Startup(창업진흥원)의 공개 공고를 수집합니다.
2026-12-25 기준 <a href="{{ base }}/compare/gov-support">공공 지원사업 공고 비교표</a>에는 <strong>29건</strong>이 있으며,
상태는 접수중 27건 · 접수예정 2건입니다. 분야별로는 수출 6 · 기술 4 · 시설·공간·보육 4 · 사업화 4 ·
멘토링·컨설팅·교육 3 · 창업교육 2 · 창업 2 · 글로벌 1 · 행사·네트워크 1 · 경영 1 · 인력 1건입니다.</p>
<p>중요한 점은 이 29건 가운데 <strong>"고효율 설비" 또는 "전력산업기반기금(전력기금)"을 직접 명시한 공고가 아직 없다</strong>는 것입니다.
전력기금을 재원으로 하는 효율개선·설비 지원 사업은 보통 한국에너지공단 등 기관 공고로 수시 게시되므로, 이 카탈로그와
기관 원문을 수시로 확인해야 합니다. 카탈로그에 없는 사업명·지원금액을 추측해 적지 않았습니다.</p>

<h2>2. 현재 카탈로그에서 확인되는 설비·에너지·안전 인접 공고 3건</h2>
<table>
  <thead><tr><th>공고</th><th>소관/수행</th><th>접수기간</th><th>마감</th><th>대상·내용</th></tr></thead>
  <tbody>
    <tr>
      <td><a href="{{ base }}/item/kspec:kr:notice:bizinfo-pbln_000000000128526">2027년 스마트공장 구축지원사업 모집 수정 공고</a></td>
      <td>중소벤처기업부 / 중소기업기술정보진흥원</td>
      <td>2026-12-07 ~ 2027-01-06</td>
      <td>D-12</td>
      <td>국내 중소·중견 제조기업. 정부일반형 · 제조AI특화 · 자율형공장 · 대중소상생형 AX선도모델. 온라인 접수(스마트공장 사업관리 시스템), 문의 044-998-0418</td>
    </tr>
    <tr>
      <td><a href="{{ base }}/item/kspec:kr:notice:bizinfo-pbln_000000000128535">2027년 대·중소기업 안전보건 상생협력사업 수정 공고</a></td>
      <td>고용노동부 / 한국산업안전보건공단</td>
      <td>2026-12-21 ~ 2027-01-06</td>
      <td>D-12</td>
      <td>사내·외 협력업체 및 지역중소기업과 상생협력사업을 수행하려는 100인 이상 모기업. 안전보건 상생협의체·기술지원·비용 지원. 온라인 접수(K2B), 문의 052-7030-631~633</td>
    </tr>
    <tr>
      <td><a href="{{ base }}/item/kspec:kr:notice:bizinfo-pbln_000000000128540">2026년 3차 AI 기반 분산에너지 특화지역 지원 사업 공고</a></td>
      <td>기후에너지환경부 / 한국에너지공단</td>
      <td>2027-02-10 ~ 2027-02-22</td>
      <td>D-59 (접수예정)</td>
      <td>분산에너지 특화지역(커뮤니티 마이크로그리드형) 내 민간기관 주관 컨소시엄. 총사업비의 50% 이내 지원. 문의 한국에너지공단 분산에너지처 052-920-0943, 0939</td>
    </tr>
  </tbody>
</table>
<p>세 공고 모두 2026-12-24 게시된 수정·신규 공고입니다. 지원금액은 29건 전부
<code>attributes.support_amount</code>가 <code>not_published</code>(공고 목록에서 제공되지 않음)로 기록되어 있으므로,
<strong>지원 한도·자부담 비율은 각 공고문 원문과 첨부파일을 직접 확인</strong>해야 합니다.</p>

<h2>3. 마감이 임박한 다른 공고 (2026-12-25 기준)</h2>
<ul>
  <li>D-2: <a href="{{ base }}/item/kspec:kr:notice:kstartup-180017">[서울시립대학교 캠퍼스타운] 2027년 서울 임팩트 트랙 시스템 창업경진대회 및 입주기업 모집</a> (2026-12-27 마감)</li>
  <li>D-3: 충남 중국(상하이) 시장개척단 추가모집(2026-12-28) · 중앙대 지역연계 창업역량 강화 프로그램(2026-12-28) · 소담스퀘어 당산 소상공인 무료 온라인 특강(2026-12-28)</li>
  <li>D-5: 제1회 한-요르단 기술융합포럼 한국 스타트업 참가 공모(2026-12-30)</li>
  <li>D-6: 창원시 1인창조기업지원센터 입주기업 모집(2026-12-31) · 벤처브릿지 오픈이노베이션 2회차(2026-12-31)</li>
</ul>
<p>설비 투자와 직접 관련이 적은 공고도 포함되어 있으니, 업종·지역·분야 필터로 골라 보세요. 비교표의 상태·D-day는
2026-12-25 기준이며, 접수기간이 지나면 <code>status</code>가 마감으로 바뀝니다.</p>

<h2>4. 신청 전 준비물 체크리스트</h2>
<table>
  <thead><tr><th>구분</th><th>준비할 것</th><th>확인 포인트</th></tr></thead>
  <tbody>
    <tr><td>기업 자격</td><td>사업자등록증, 중소기업 확인서, 최근 매출·상시근로자 현황</td><td>공고문의 업종·규모·지역 제한(예: 제조기업, 100인 이상 모기업 등)</td></tr>
    <tr><td>재무·세무</td><td>최근 재무제표, 부가세 과세표준증명, 국세·지방세 완납증명</td><td>공고문이 요구하는 연도·발급일 기준</td></tr>
    <tr><td>설비 견적</td><td>2곳 이상의 견적서</td><td>품목·규격·수량·단가·VAT 포함/별도·납기·A/S 명시. K-SpecHub 단가를 기준선으로 활용</td></tr>
    <tr><td>설비 사양</td><td>정격 용량(kW·W), 효율, 기존 설비 대비 절감량 산출 근거</td><td>전기요금 고지서·계약전력·운전시간으로 계산</td></tr>
    <tr><td>인증·성적서</td><td>KC 인증서, KS 인증서, 시험 성적서 사본</td><td>K-SpecHub 카탈로그의 <code>certifications</code>는 모두 <code>not_published</code> → 판매처에 사본 요청</td></tr>
    <tr><td>신청 시스템</td><td>온라인 접수 계정, 공동인증서, 첨부파일</td><td>공고별 접수처가 다름(스마트공장 사업관리 시스템, K2B, 한국에너지공단 등)</td></tr>
    <tr><td>일정</td><td>접수 마감 D-day, 보완 요청 기한</td><td>마감일 17시 등 시간 기준은 공고문 확인</td></tr>
  </tbody>
</table>

<h2>5. 견적서와 카탈로그 단가를 연결하는 방법</h2>
<p>지원사업 견적서에 붙는 전기·배전자재 단가는 카탈로그 실측값으로 기준선을 잡을 수 있습니다. 예를 들어
누전차단기 20A 2.5kA 2P는 5,060원(상도일렉트릭 SIE-32)~15,400원(LS일렉트릭 32GRhS) 범위이고,
단자대 20A 20P는 4,190원(VAT 별도 → 4,609원)~7,700원(VAT 별도 환산)입니다. 견적서의 단가가 이 범위를 크게 벗어나면
규격·브랜드·VAT 조건이 다른지 확인해 보세요. 가격의 기준(가격유형·VAT·확인 시각)과 빈칸의 의미는
<a href="{{ base }}/guides/kc-certification-vat-price-guide">VAT·인증 단가 비교 가이드</a>에서 더 자세히 다룹니다.</p>

<h2>6. 사후관리 체크리스트</h2>
<ul>
  <li>지원금 정산에 필요한 세금계산서·납품확인서·검수조서 보관</li>
  <li>사업 완료 보고 및 실적 증빙(설비 가동·절감량) 제출 일정 확인</li>
  <li>사후 실사·유지관리 기간 조건 확인 — 공고문마다 다름</li>
  <li>지원금 교부 후 변경 사항(설비 사양·납기 변경) 발생 시 사전 협의</li>
</ul>

<h2>자주 묻는 질문</h2>
<p><strong>Q. 전력기금(전력산업기반기금)으로 고효율 설비를 지원받을 수 있나요?</strong><br>
A. 현재 K-SpecHub 카탈로그 29건에는 전력기금·고효율 설비를 직접 명시한 공고가 없습니다. 재원별 사업은 기관 공고로 수시 게시되므로
<a href="{{ base }}/compare/gov-support">공공 지원사업 공고 비교표</a>와 한국에너지공단 등 기관 원문을 확인하세요.</p>
<p><strong>Q. 공고에 지원금액이 비어 있는데 얼마인가요?</strong><br>
A. K-SpecHub가 수집한 공개 목록에 지원금액 필드가 없어 <code>null_reason: not_published</code>로 남긴 것입니다.
금액을 추측하지 않으며, 공고문 원문·첨부파일에서 확인해야 합니다.</p>
""",
    },
]


GUIDE_BY_SLUG: dict[str, dict[str, Any]] = {g["slug"]: g for g in GUIDES}


def guide_catalog_summary(items: list[Any]) -> dict[str, int]:
    """가이드 페이지에 표시할 카탈로그 실측 요약(생성 시점 데이터 기준)."""
    total = len(items)
    priced = 0
    offers = 0
    vat_incl = vat_excl = vat_none = 0
    for it in items:
        if it.offers:
            priced += 1
        for o in it.offers:
            offers += 1
            if o.vat_included is True:
                vat_incl += 1
            elif o.vat_included is False:
                vat_excl += 1
            else:
                vat_none += 1
    return {"items": total, "priced_items": priced, "offers": offers,
            "vat_incl": vat_incl, "vat_excl": vat_excl, "vat_none": vat_none,
            "guides": len(GUIDES)}
