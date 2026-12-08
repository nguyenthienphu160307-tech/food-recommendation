import json
import logging
from typing import Dict, Optional
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.guest_guard import enforce_guest_chat_limit
from app.core.prompt_template import (
    SYSTEM_PROMPT_TEMPLATE,
    _rule_based_extract,
    build_ai_explanation,
    build_extraction_prompt,
    extract_criteria_from_prompt_async,
    get_dining_criteria_json_schema,
)
from app.schemas.ai_search import (
    AISearchRecommendRequest,
    AISearchRecommendResponse,
    DiningCriteriaSchema,
    ExtractCriteriaRequest,
    ExtractCriteriaResponse,
    LLMParseAndSaveRequest,
    LLMParseAndSaveResponse,
    MultiTurnRestaurantItem,
    QueryRelaxationInfo,
    QueryRelaxationRequest,
    QueryRelaxationResponse,
)
from app.services.ai_recommendation_pipeline import AIRecommendationPipeline
from app.services.chat_session_service import ChatSessionService
from app.services.llm_service import LLMService
from app.services.multi_turn_state_machine import SearchSessionState, VALID_STATE_TRANSITIONS
from app.services.query_relaxation_service import QueryRelaxationService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/search", tags=["AI Prompt & Trích xuất Tiêu chí"])

PROMPT_CACHE: Dict[str, DiningCriteriaSchema] = {}


@router.get(
    "/prompt-schema",
    summary="Xem thiết kế Prompt Template & JSON Schema trích xuất tiêu chí ăn uống",
)
def get_prompt_and_schema():
    sample_query = "Nhóm 4 người muốn ăn đồ nướng ở Quận 1 có chỗ đậu ô tô dưới 300k/người, có phòng riêng"
    return {
        "json_schema": get_dining_criteria_json_schema(),
        "system_prompt_template": SYSTEM_PROMPT_TEMPLATE,
        "rendered_prompt_example": build_extraction_prompt(sample_query),
        "configured_providers": LLMService.get_configured_providers(),
    }


@router.post(
    "/extract-criteria",
    response_model=ExtractCriteriaResponse,
    summary="Trích xuất tiêu chí ăn uống từ truy vấn tự nhiên",
)
async def extract_dining_criteria(
    payload: ExtractCriteriaRequest,
    db: Session = Depends(get_db),
):
    prompt_key = payload.prompt.strip().lower()

    if getattr(payload, "provider", None) == "rule_based":
        criteria = _rule_based_extract(payload.prompt, payload.current_context)
        engine_used = "rule_based_nlp"
    elif not payload.current_context and prompt_key in PROMPT_CACHE:
        criteria = PROMPT_CACHE[prompt_key]
        engine_used = "memory_cache"
    else:
        criteria, engine_used = await extract_criteria_from_prompt_async(
            user_prompt=payload.prompt,
            current_context=payload.current_context,
        )
        if engine_used == "rule_based_nlp_fallback" and getattr(payload, "provider", None) == "rule_based":
            engine_used = "rule_based_nlp"

        if not payload.current_context:
            PROMPT_CACHE[prompt_key] = criteria

    explanation = build_ai_explanation(criteria)

    if getattr(payload, "session_id", None):
        try:
            ChatSessionService.save_message(db, payload.session_id, "user", payload.prompt)
            ChatSessionService.save_message(db, payload.session_id, "ai", explanation)

            other_cond = criteria.other_conditions.model_dump(exclude_none=True)
            other_cond_str = json.dumps(other_cond, ensure_ascii=False) if other_cond else None

            ChatSessionService.save_criteria(
                db=db,
                session_id=payload.session_id,
                location_text=criteria.location_text,
                cuisine=criteria.cuisine,
                budget=criteria.budget,
                has_parking=criteria.has_parking if criteria.has_parking is not None else False,
                other_conditions=other_cond_str,
            )
        except Exception as exc:
            logger.error("Lỗi khi lưu tin nhắn phiên chat: %s", exc)

    return ExtractCriteriaResponse(
        prompt=payload.prompt,
        extracted_criteria=criteria,
        ai_explanation=explanation,
        extraction_engine=engine_used,
    )


@router.post(
    "/llm-parse-and-save",
    response_model=LLMParseAndSaveResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Phân tích câu chat bằng LLM và tự động khởi tạo phiên nếu chưa có",
)
def parse_and_save_ai_search(
    payload: LLMParseAndSaveRequest,
    session_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    if session_id is None:
        new_sess = ChatSessionService.create_session(db, user_id=payload.user_id)
        session_id = new_sess.session_id

    result = LLMService.parse_and_save_to_criteria(
        db=db,
        session_id=session_id,
        user_message=payload.message,
        provider=payload.provider or "auto",
        user_id=payload.user_id,
    )
    return LLMParseAndSaveResponse(**result)


@router.post(
    "/ai-recommend",
    response_model=AISearchRecommendResponse,
    summary="Gợi ý nhà hàng thông minh kết hợp lọc không gian và xếp hạng đa tiêu chí",
)
async def ai_search_and_recommend(
    request: Request,
    payload: AISearchRecommendRequest,
    db: Session = Depends(get_db),
):
    enforce_guest_chat_limit(request)

    prompt_key = payload.prompt.strip().lower()

    if not payload.current_context and prompt_key in PROMPT_CACHE:
        criteria = PROMPT_CACHE[prompt_key]
        engine_used = "memory_cache"
    else:
        criteria, engine_used = await extract_criteria_from_prompt_async(
            user_prompt=payload.prompt,
            current_context=payload.current_context,
        )
        if not payload.current_context:
            PROMPT_CACHE[prompt_key] = criteria

    pipeline_output = AIRecommendationPipeline.query_and_rank(
        db=db,
        criteria=criteria,
        user_lat=payload.user_lat,
        user_lng=payload.user_lng,
        radius_km=payload.radius_km,
        top_n=payload.top_n,
    )

    explanation = build_ai_explanation(criteria)
    if getattr(payload, "session_id", None):
        try:
            ChatSessionService.save_message(db, payload.session_id, "user", payload.prompt)
            ChatSessionService.save_message(db, payload.session_id, "ai", explanation)
        except Exception as exc:
            logger.error("Lỗi khi lưu tin nhắn phiên chat AI Recommend: %s", exc)

    return AISearchRecommendResponse(
        prompt=payload.prompt,
        extracted_criteria=criteria,
        resolved_location=pipeline_output["resolved_location"],
        ai_explanation=explanation,
        extraction_engine=engine_used,
        total_candidates=pipeline_output["total_candidates"],
        top_n=payload.top_n,
        recommendations=pipeline_output["recommendations"],
    )


@router.get(
    "/state-diagram",
    summary="Lấy siêu dữ liệu các trạng thái của vòng đời phiên tìm kiếm",
)
def get_state_diagram_metadata():
    return {
        "task_code": "TE9C669",
        "diagram_name": "Vòng đời phiên tìm kiếm đa lượt - Hình 8.2",
        "states": [{"state": s.value, "name": s.name} for s in SearchSessionState],
        "valid_transitions": {
            k.value: [v.value for v in vals] for k, vals in VALID_STATE_TRANSITIONS.items()
        },
    }


@router.post(
    "/relax",
    response_model=QueryRelaxationResponse,
    summary="Tìm kiếm kèm cơ chế tự động nới lỏng điều kiện",
)
def relax_search_endpoint(
    payload: QueryRelaxationRequest,
    db: Session = Depends(get_db),
):
    results, meta = QueryRelaxationService.relax_and_search(
        db=db,
        lat=payload.lat,
        lng=payload.lng,
        radius_km=payload.radius_km,
        cuisine=payload.cuisine,
        budget=payload.budget,
        price_min=payload.price_min,
        price_max=payload.price_max,
        min_rating=payload.min_rating,
        has_parking=payload.has_parking,
        has_private_room=payload.has_private_room,
        has_outdoor=payload.has_outdoor,
        pet_friendly=payload.pet_friendly,
        vegetarian_support=payload.vegetarian_support,
        limit=payload.limit,
    )
    items = [
        MultiTurnRestaurantItem(
            id=r.id,
            name=r.name,
            address=r.address,
            cuisine_type=r.cuisine_type,
            avg_rating=r.avg_rating,
            min_price=r.min_price,
            max_price=r.max_price,
            distance_km=dist,
            cover_image_url=r.images[0].image_url if r.images else None,
            has_parking=r.amenities.has_parking if r.amenities else False,
            has_private_room=r.amenities.has_private_room if r.amenities else False,
        )
        for r, dist in results
    ]
    return QueryRelaxationResponse(
        results_count=len(items),
        is_relaxed=bool(meta.get("relaxation_applied")),
        relaxation_info=QueryRelaxationInfo(**meta),
        results=items,
    )