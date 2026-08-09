"""Public Foodpanda ingestion API."""

from ._config import FOODPANDA_REVIEW_MODAL

from ._common import (
    make_scoped_id,
    normalize_foodpanda_rating,
    normalize_foodpanda_text,
    normalize_source_url,
    normalize_ui_text,
    parse_foodpanda_relative_time,
    parse_scraped_datetime,
)
from .foodpanda import (
    canonical_foodpanda_shop_url,
    collect_foodpanda_review_response,
    derive_foodpanda_entity_name,
    dismiss_foodpanda_overlays,
    exhaust_foodpanda_reviews,
    extract_foodpanda_overall_rating,
    find_foodpanda_review_objects,
    foodpanda_dom_signature,
    foodpanda_review_id,
    foodpanda_review_modal_locator,
    foodpanda_reviews_url,
    foodpanda_vendor_code,
    harvest_foodpanda_records,
    is_foodpanda_modal_open,
    is_real_foodpanda_review,
    mounted_foodpanda_reviews,
    normalize_foodpanda_record,
    open_foodpanda_review_surface,
    scrape_foodpanda_reviews,
    scrape_foodpanda_reviews_api,
    wait_for_foodpanda_review_modal,
)
from .lifecycle import (
    ensure_mongo_indexes,
    get_db,
    save_content_obj_to_mongo,
    save_session_data_to_mongo,
    show_tracking_status_db,
)
from .storage import add_feedback, get_or_create_content, session_data

__all__ = [name for name in globals() if not name.startswith("_")]
