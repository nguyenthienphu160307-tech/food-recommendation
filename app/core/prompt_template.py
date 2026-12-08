import json
import logging
import os
import re
from typing import Any, Dict, Optional, Tuple
import httpx
from dotenv import load_dotenv

from app.schemas.ai_search import DiningCriteriaSchema, OtherConditionsSchema

load_dotenv(override=True)
logger = logging.getLogger(__name__)

_LAST_AI_REPLY: Dict[str, str] = {}


def get_dining_criteria_json_schema() -> Dict[str, Any]:
    """Trả về JSON Schema chuẩn của DiningCriteriaSchema phục vụ LLM."""
    return DiningCriteriaSchema.model_json_schema()


SYSTEM_PROMPT_TEMPLATE = """Bạn là trợ lý ẩm thực AI của hệ thống Smart Dining tại TP.HCM.
Nhiệm vụ của bạn là phân tích câu truy vấn tiếng Việt của người dùng và trả về JSON hợp lệ gồm các tiêu chí tìm quán ăn kèm một câu phản hồi tự nhiên, thân thiện.

### QUY TẮC TRÍCH XUẤT BẮT BUỘC:
1. Chỉ trả về duy nhất một đối tượng JSON hợp lệ, không bọc markdown, không giải thích thêm ngoài JSON.
2. Chuẩn hóa các trường dữ liệu:
   - `location_text`: Địa danh, tên đường, phường, quận/huyện (VD: "Quận 1", "Bình Thạnh", "Gò Vấp", "Thủ Đức"). Không có thì để `null`.
   - `cuisine`: Chuẩn hóa về danh mục phù hợp ("BBQ Hàn Quốc", "Món Chay", "Cơm tấm", "Món Việt", "Hải Sản", "Món Nhật", "Món Âu", "Món Thái", "Món Hoa", "Cà Phê & Bánh"). Không có thì để `null`.
   - `budget`: Số nguyên VNĐ (VD: "300k" -> 300000, "1.5 triệu" -> 1500000). Không có thì để `null`.
   - `has_parking`: `true` nếu cần chỗ đậu ô tô/gửi xe, `false` nếu nói không cần, ngược lại `null`.
   - `other_conditions`:
     + `has_private_room`: `true` nếu cần phòng riêng/VIP/yên tĩnh.
     + `pet_friendly`: `true` nếu mang theo thú cưng/chó mèo.
     + `vegetarian_support`: `true` nếu cần có món chay.
     + `has_outdoor`: `true` nếu cần ngoài trời/sân vườn/rooftop.
     + `group_size`: Số nguyên chỉ số người ăn.
   - `ai_reply`: Câu trả lời ngắn gọn, tự nhiên bằng tiếng Việt xác nhận nhu cầu của khách.

### JSON SCHEMA TIÊU CHÍ:
{json_schema}
"""


def build_extraction_prompt(user_prompt: str, current_context: Optional[Dict[str, Any]] = None) -> str:
    schema_str = json.dumps(get_dining_criteria_json_schema(), ensure_ascii=False, indent=2)
    base_prompt = SYSTEM_PROMPT_TEMPLATE.format(json_schema=schema_str)

    context_block = ""
    if current_context:
        context_block = (
            "\n### NGỮ CẢNH HỘI THOẠI TRƯỚC ĐÓ:\n"
            f"{json.dumps(current_context, ensure_ascii=False)}\n"
        )

    return f'{base_prompt}{context_block}\n### TRUY VẤN CỦA NGƯỜI DÙNG:\nInput: "{user_prompt}"\nOutput:\n'


def _rule_based_extract(user_prompt: str, current_context: Optional[Dict[str, Any]] = None) -> DiningCriteriaSchema:
    """Bộ trích xuất NLP dựa trên quy tắc làm phương án dự phòng khi mất kết nối API."""
    text = user_prompt.lower()
    ctx = current_context or {}
    other_ctx = ctx.get("other_conditions") or {}

    location_text = ctx.get("location_text")
    loc_match = re.search(
        r"(quận\s*\d+|q\.?\s*\d+|gò vấp|bình thạnh|thủ đức|tân bình|tân phú|bình tân|phú nhuận|đa kao|nhà bè|bình chánh|hóc môn|củ chi|cần giờ)",
        text,
    )
    if loc_match:
        raw_loc = loc_match.group(1).strip()
        location_text = raw_loc.upper() if raw_loc.startswith("q") and not raw_loc.startswith("quận") else raw_loc.title()

    cuisine = ctx.get("cuisine")
    if any(k in text for k in ["nướng", "bbq", "hàn quốc"]):
        cuisine = "BBQ Hàn Quốc"
    elif any(k in text for k in ["hải sản", "seafood", "tôm", "cua", "ốc", "mực"]):
        cuisine = "Hải Sản"
    elif any(k in text for k in ["cà phê", "cafe", "trà sữa", "nước uống", "trà"]):
        cuisine = "Cà Phê & Bánh"
    elif any(k in text for k in ["món âu", "pizza", "steak", "pasta", "spaghetti", "bít tết"]):
        cuisine = "Món Âu"
    elif any(k in text for k in ["món nhật", "sushi", "sashimi", "ramen", "nhật"]):
        cuisine = "Món Nhật"
    elif any(k in text for k in ["món hoa", "dimsum", "há cảo", "tiều", "trung hoa"]):
        cuisine = "Món Hoa"
    elif any(k in text for k in ["món thái", "tomyum", "pad thái", "thái"]):
        cuisine = "Món Thái"
    elif any(k in text for k in ["chay", "thanh đạm", "vegan"]):
        cuisine = "Món Chay"
    elif "cơm tấm" in text or "sườn bì" in text:
        cuisine = "Cơm tấm"
    elif any(k in text for k in ["phở", "bún", "món việt", "lẩu"]):
        cuisine = "Món Việt"

    budget = ctx.get("budget")
    m_k = re.search(r"(\d+(?:[\.,]\d+)?)\s*(?:k|nghìn|ngàn)\b", text)
    m_tr = re.search(r"(\d+(?:[\.,]\d+)?)\s*(?:triệu|tr|củ)\b", text)
    if m_k:
        budget = int(float(m_k.group(1).replace(",", ".")) * 1000)
    elif m_tr:
        budget = int(float(m_tr.group(1).replace(",", ".")) * 1000000)

    has_parking = ctx.get("has_parking")
    if any(k in text for k in ["đỗ ô tô", "đậu ô tô", "đậu xe", "đỗ xe", "bãi xe", "bãi đỗ", "gửi xe", "gửi ô tô", "chỗ đậu"]):
        has_parking = "không cần" not in text

    group_match = re.search(r"(\d+)\s*(?:người|khách)", text)
    group_size = int(group_match.group(1)) if group_match else (2 if "cặp đôi" in text else other_ctx.get("group_size"))

    return DiningCriteriaSchema(
        location_text=location_text,
        cuisine=cuisine,
        budget=budget,
        has_parking=has_parking,
        other_conditions=OtherConditionsSchema(
            has_private_room=other_ctx.get("has_private_room") or bool(re.search(r"phòng (riêng|vip)|yên tĩnh", text)),
            pet_friendly=other_ctx.get("pet_friendly") or bool(re.search(r"thú cưng|chó|mèo", text)),
            vegetarian_support=other_ctx.get("vegetarian_support") or bool(re.search(r"chay|thuần chay", text)),
            has_outdoor=other_ctx.get("has_outdoor") or bool(re.search(r"ngoài trời|sân vườn|thoáng mát", text)),
            group_size=group_size,
        ),
    )


def build_ai_explanation(criteria: DiningCriteriaSchema) -> str:
    """Ưu tiên câu trả lời tự nhiên do Gemini sinh ra, dự phòng ghép chuỗi từ tiêu chí."""
    cache_key = criteria.model_dump_json()
    if cache_key in _LAST_AI_REPLY:
        return _LAST_AI_REPLY[cache_key]

    parts = []
    if criteria.cuisine:
        parts.append(f"ẩm thực **{criteria.cuisine}**")
    if criteria.location_text:
        parts.append(f"tại khu vực **{criteria.location_text}**")
    if criteria.budget:
        parts.append(f"ngân sách dưới **{criteria.budget:,}đ/người**".replace(",", "."))
    if criteria.has_parking:
        parts.append("có **bãi đỗ ô tô**")

    conds = []
    if criteria.other_conditions.has_private_room:
        conds.append("phòng riêng yên tĩnh")
    if criteria.other_conditions.pet_friendly:
        conds.append("cho phép mang thú cưng")
    if criteria.other_conditions.vegetarian_support:
        conds.append("hỗ trợ món chay")
    if criteria.other_conditions.has_outdoor:
        conds.append("không gian ngoài trời")

    if conds:
        parts.append("kèm tiện ích: " + ", ".join(conds))

    if not parts:
        return "Hệ thống đã ghi nhận yêu cầu và sẽ gợi ý các địa điểm có đánh giá cao nhất."
    return "Đã bóc tách tiêu chí: Ưu tiên nhà hàng " + ", ".join(parts) + "."


def _clean_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def extract_criteria_from_prompt_async(
    user_prompt: str,
    current_context: Optional[Dict[str, Any]] = None,
) -> Tuple[DiningCriteriaSchema, str]:
    """Gọi trực tiếp Google Gemini API với timeout 15s và tự động chuyển model dự phòng."""
    load_dotenv(override=True)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not gemini_key or gemini_key.startswith("your_"):
        logger.warning("Chưa cấu hình GEMINI_API_KEY hợp lệ trong .env")
        return _rule_based_extract(user_prompt, current_context), "rule_based_no_api_key"

    full_prompt = build_extraction_prompt(user_prompt, current_context)
    payload = {
        "contents": [{"parts": [{"text": full_prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }

    configured_model = os.getenv("GEMINI_MODEL", "").strip()
    models_to_try = [configured_model] if configured_model else []
    for model_name in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
        if model_name not in models_to_try:
            models_to_try.append(model_name)
    async with httpx.AsyncClient(timeout=15.0) as client:
        for model_name in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={gemini_key}"
            try:
                resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    logger.error("Gemini %s trả về HTTP %s: %s", model_name, resp.status_code, resp.text[:300])
                    continue

                data = resp.json()
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed_dict = json.loads(_clean_json_text(raw_text))
                ai_reply = parsed_dict.pop("ai_reply", None)

                criteria = DiningCriteriaSchema(**parsed_dict)
                if ai_reply:
                    _LAST_AI_REPLY[criteria.model_dump_json()] = ai_reply
                return criteria, f"google_gemini:{model_name}"
            except Exception as exc:
                logger.error("Lỗi gọi Gemini (%s): %s", model_name, exc)

    return _rule_based_extract(user_prompt, current_context), "rule_based_nlp_fallback"