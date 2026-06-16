from flask import Flask, request, jsonify, Response, stream_with_context
import requests
import json
import re

app = Flask(__name__)

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "gemma3:1b"

scenario_index = 0

SCENARIOS = [
    {
        "relatedAsset": "삼성전자",
        "strategyType": "공격형",
        "titleFallback": "AI 반도체 수요 확대로 삼성전자 강세",
        "bodyFallback": "AI 서버와 고성능 반도체 수요가 증가하면서 삼성전자에 대한 투자심리가 크게 개선되었습니다.",
        "context": "반도체 수요 증가는 삼성전자와 코스피200 ETF에 긍정적으로 작용할 수 있습니다.",
        "assetImpacts": [0.12, 0.02, 0.04, -0.02, -0.01],
        "direction": "삼성전자는 강하게 상승해야 한다."
    },
    {
        "relatedAsset": "스페이스X",
        "strategyType": "공격형",
        "titleFallback": "스페이스X 대형 발사 성공",
        "bodyFallback": "대형 위성 발사 프로젝트가 성공하면서 우주산업 성장 기대감이 커졌습니다.",
        "context": "우주 발사 성공과 위성 계약 증가는 스페이스X 같은 성장형 우주기업에 큰 영향을 줄 수 있습니다.",
        "assetImpacts": [0.01, 0.12, 0.02, -0.02, -0.01],
        "direction": "스페이스X는 강하게 상승해야 한다."
    },
    {
        "relatedAsset": "코스피200 ETF",
        "strategyType": "균형형",
        "titleFallback": "한국 수출 지표 개선으로 코스피200 ETF 상승",
        "bodyFallback": "반도체 수출 회복과 외국인 순매수 증가로 한국시장 투자심리가 개선되었습니다.",
        "context": "한국시장 지표 개선은 삼성전자와 코스피200 ETF에 함께 긍정적으로 작용할 수 있습니다.",
        "assetImpacts": [0.05, 0.01, 0.09, -0.01, -0.01],
        "direction": "코스피200 ETF는 상승해야 한다."
    },
    {
        "relatedAsset": "금 ETF",
        "strategyType": "방어형",
        "titleFallback": "경기침체 우려로 금 ETF 강세",
        "bodyFallback": "글로벌 경기침체 우려가 커지면서 위험자산 선호가 약해지고 금 ETF 같은 안전자산 선호가 강해졌습니다.",
        "context": "위기 상황에서는 금 ETF와 미국국채 ETF 같은 안전자산 선호가 강해질 수 있습니다.",
        "assetImpacts": [-0.06, -0.08, -0.04, 0.09, 0.06],
        "direction": "금 ETF는 상승하고 주식형 자산은 하락해야 한다."
    },
    {
        "relatedAsset": "미국국채 ETF",
        "strategyType": "방어형",
        "titleFallback": "금리 인하 기대감으로 미국국채 ETF 상승",
        "bodyFallback": "중앙은행의 금리 인하 가능성이 커지면서 채권형 자산에 대한 관심이 증가했습니다.",
        "context": "금리 인하 기대는 채권 가격에 긍정적으로 작용할 수 있으며, 미국국채 ETF에 유리할 수 있습니다.",
        "assetImpacts": [0.02, 0.03, 0.02, 0.01, 0.09],
        "direction": "미국국채 ETF는 상승해야 한다."
    },
    {
        "relatedAsset": "스페이스X",
        "strategyType": "방어형",
        "titleFallback": "성장주 과열 우려로 스페이스X 조정",
        "bodyFallback": "단기간 성장주 가격이 빠르게 오르면서 밸류에이션 부담이 커졌고, 스페이스X에 조정 압력이 발생했습니다.",
        "context": "성장주 과열 구간에서는 변동성이 큰 자산이 하락하고 안전자산 선호가 높아질 수 있습니다.",
        "assetImpacts": [-0.02, -0.10, -0.02, 0.04, 0.03],
        "direction": "스페이스X는 하락하고 금 ETF와 미국국채 ETF는 상승해야 한다."
    }
]


def extract_json(text):
    try:
        return json.loads(text)
    except Exception:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)

    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None

    return None


def normalize_text(value, fallback):
    if value is None:
        return fallback

    value = str(value).strip()

    if value == "":
        return fallback

    return value


def build_fallback_response(scenario, reason):
    return {
        "newsTitle": scenario["titleFallback"],
        "newsBody": scenario["bodyFallback"],
        "retrievedContext": scenario["context"],
        "npcDialogue": "현재 뉴스에 따라 " + scenario["relatedAsset"] + " 중심으로 시장이 움직일 가능성이 있습니다.",
        "strategyType": scenario["strategyType"],
        "relatedAsset": scenario["relatedAsset"],
        "questText": "퀘스트: 뉴스 발생 후 " + scenario["relatedAsset"] + "의 가격 변화와 총자산 변화를 확인하세요.",
        "assetImpacts": scenario["assetImpacts"],
        "rawModelText": "fallback 사용: " + reason
    }


@app.route("/", methods=["GET"])
def home():
    return "LLM Economy RPG Flask Server is running. Use /health or /economy-news."


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "model": OLLAMA_MODEL
    })


@app.route("/economy-news", methods=["POST"])
def economy_news():
    global scenario_index

    data = request.get_json(silent=True) or {}
    selected_asset = data.get("selectedAsset", "삼성전자")
    current_prices = data.get("currentPrices", [])

    scenario = SCENARIOS[scenario_index % len(SCENARIOS)]
    scenario_index += 1

    prompt = f"""
너는 Unity 경제 RPG 게임의 실제 LLM 게임 마스터다.

현재 게임 자산:
1. 삼성전자
2. 스페이스X
3. 코스피200 ETF
4. 금 ETF
5. 미국국채 ETF

현재 플레이어가 선택한 종목: {selected_asset}
현재 가격 배열: {current_prices}

이번 뉴스의 핵심 자산은 "{scenario['relatedAsset']}"이다.
이번 뉴스 방향은 "{scenario['direction']}"이다.
이번 NPC 전략은 "{scenario['strategyType']}"이다.

중요 규칙:
- 반드시 한국어로 작성한다.
- 반드시 "{scenario['relatedAsset']}" 중심의 경제 뉴스를 작성한다.
- 뉴스 내용은 "{scenario['direction']}"와 모순되면 안 된다.
- 실제 가격 영향도는 게임 서버가 따로 계산하므로, 너는 assetImpacts를 만들지 않는다.
- JSON만 출력한다.
- 마크다운, 코드블록, 설명문은 쓰지 않는다.

반드시 아래 JSON 형식만 출력해라.

{{
  "newsTitle": "뉴스 제목",
  "newsBody": "뉴스 본문 1~2문장",
  "retrievedContext": "검색 기반 컨텍스트 설명",
  "npcDialogue": "NPC가 플레이어에게 말하는 투자 조언",
  "questText": "플레이어에게 줄 짧은 퀘스트"
}}
"""

    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "system",
                "content": "너는 한국어로만 답하는 Unity 게임용 경제 뉴스 생성 AI다. 반드시 JSON만 출력한다."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "options": {
            "temperature": 0.7
        }
    }

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=60)
        response.raise_for_status()

        ollama_data = response.json()
        content = ollama_data.get("message", {}).get("content", "")

        parsed = extract_json(content)

        if parsed is None:
            return jsonify(build_fallback_response(scenario, "JSON 파싱 실패: " + content))

        news_title = normalize_text(parsed.get("newsTitle"), scenario["titleFallback"])
        news_body = normalize_text(parsed.get("newsBody"), scenario["bodyFallback"])
        retrieved_context = normalize_text(parsed.get("retrievedContext"), scenario["context"])
        npc_dialogue = normalize_text(
            parsed.get("npcDialogue"),
            "현재 뉴스에 따라 " + scenario["relatedAsset"] + " 중심으로 시장이 움직일 가능성이 있습니다."
        )
        quest_text = normalize_text(
            parsed.get("questText"),
            "퀘스트: 뉴스 발생 후 " + scenario["relatedAsset"] + "의 가격 변화와 총자산 변화를 확인하세요."
        )

        combined_text = news_title + " " + news_body

        if scenario["relatedAsset"] not in combined_text:
            news_title = scenario["titleFallback"]
            news_body = scenario["bodyFallback"]

        result = {
            "newsTitle": news_title,
            "newsBody": news_body,
            "retrievedContext": retrieved_context,
            "npcDialogue": npc_dialogue,
            "strategyType": scenario["strategyType"],
            "relatedAsset": scenario["relatedAsset"],
            "questText": quest_text,
            "assetImpacts": scenario["assetImpacts"],
            "rawModelText": content
        }

        return jsonify(result)

    except Exception as e:
        return jsonify(build_fallback_response(scenario, str(e)))


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")

    payload = {
        "model": OLLAMA_MODEL,
        "stream": True,
        "messages": [
            {"role": "user", "content": message}
        ]
    }

    try:
        response = requests.post(OLLAMA_URL, stream=True, json=payload)
    except requests.exceptions.ConnectionError:
        return "Ollama 서버에 연결할 수 없습니다. Ollama가 실행 중인지 확인해주세요.", 503
    except requests.exceptions.HTTPError as e:
        return f"Ollama API 호출 실패: HTTP 에러 발생 ({e}).", 502
    except Exception as e:
        return f"예상치 못한 오류가 발생했습니다: {str(e)}", 500

    def generate():
        for line in response.iter_lines():
            if line:
                yield line + b"\n"

    return Response(stream_with_context(generate()), content_type="application/x-ndjson")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True, use_reloader=False)