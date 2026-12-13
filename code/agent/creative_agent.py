"""Creative Vision Agent: Multimodal image/video inspection and creative recommendations."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from agent.schemas import CreativeRecommendation, DecisionSpec
from config import CONFIG, DATASET_DIR
from tools.creative_inspector import inspect_creative_assets
from tools.evidence_ledger import EvidenceLedger
from tools.video_inspector import analyze_video_segments, inspect_video_file
from utils.logger import TraceLogger


def _vlm_inspect_image(media_rel_path: str, ad_copy: str, question: str, trace_logger: Optional[TraceLogger]) -> Optional[str]:
    """Use Gemini VLM when API key is configured; return None if unavailable."""
    if not (CONFIG.has_llm_api and CONFIG.gemini_api_key):
        return None
    full_path = DATASET_DIR / media_rel_path
    if not full_path.exists():
        return None
    try:
        from google import genai
        from PIL import Image
        client = genai.Client(api_key=CONFIG.gemini_api_key)
        img = Image.open(full_path)
        prompt = (
            f"Inspect this ad creative image. Ad copy: {ad_copy!r}. "
            f"Request context: {question[:300]}. "
            f"Briefly list visible text/claims, product shown, and any copy/visual mismatch."
        )
        resp = client.models.generate_content(model=CONFIG.vision_model, contents=[prompt, img])
        usage = getattr(resp, "usage_metadata", None)
        if trace_logger and usage:
            trace_logger.record_model_call(
                "google-genai",
                CONFIG.vision_model,
                getattr(usage, "prompt_token_count", 0) or 0,
                getattr(usage, "candidates_token_count", 0) or 0,
            )
        return (resp.text or "").strip()
    except Exception:
        return None


def run_creative_vision(
    spec: DecisionSpec,
    data_bundle: dict[str, Any],
    ledger: EvidenceLedger,
    trace_logger: Optional[TraceLogger] = None,
) -> tuple[list[CreativeRecommendation], dict[str, Any]]:
    """Inspect creative assets (images, videos, segments, copy) and produce recommendations."""
    deliveries = data_bundle["deliveries"]
    ad_map = data_bundle["ads"]
    ref_deliv = data_bundle.get("reference_delivery")

    relevant_ad_ids = sorted({d["ad_id"] for d in deliveries})
    relevant_ads = [ad_map[aid] for aid in relevant_ad_ids if aid in ad_map]
    asset_infos = inspect_creative_assets(relevant_ads)
    asset_by_ad = {a["ad_id"]: a for a in asset_infos}

    delivery_ids = [d["delivery_id"] for d in deliveries]
    vid_segments = analyze_video_segments(delivery_ids, as_of=spec.as_of)

    video_meta: dict[str, Any] = {}
    for a in asset_infos:
        if a["media_info"].get("media_type") == "video" and a["media_info"].get("exists"):
            video_meta[a["ad_id"]] = inspect_video_file(a["media_info"]["media_path"])

    # Record video segment evidence in ledger
    for did, segs in vid_segments.items():
        if segs:
            best_cta_seg = max(segs, key=lambda s: int(s.get("cta_clicks") or 0))
            ledger.add(
                source_id=best_cta_seg["segment_report_id"],
                source_type="video_segment",
                delivery_id=did,
                detail=(
                    f"Segment {best_cta_seg['timestamp_range']} had {best_cta_seg['cta_clicks']} CTA clicks "
                    f"({best_cta_seg['playbacks_at_start']} -> {best_cta_seg['playbacks_at_end']} playbacks)."
                ),
            )

    recommendations: list[CreativeRecommendation] = []
    needs_creative_rec = (
        spec.is_creative_placement_ab_question
        or spec.is_peer_benchmark_question
        or spec.is_disappointing_launch_question
        or bool(spec.required_creative_phrase)
        or spec.allow_top_crop_pct is not None
        or spec.image_locked_no_crop
        or "creative" in spec.question.lower()
        or "keep visible" in spec.question.lower()
        or "opening" in spec.question.lower()
        or "brief" in spec.question.lower()
    )

    if needs_creative_rec:
        # 1. Video segment optimization (e.g., high-CTA segment appearing after 00:00)
        for d in deliveries:
            did = d["delivery_id"]
            aid = d["ad_id"]
            segs = vid_segments.get(did, [])
            if segs and len(segs) >= 2:
                first_seg = segs[0]
                best_seg = max(segs, key=lambda s: int(s.get("cta_clicks") or 0))
                if best_seg["segment_report_id"] != first_seg["segment_report_id"] and (best_seg.get("cta_clicks") or 0) > (first_seg.get("cta_clicks") or 0):
                    recommendations.append(
                        CreativeRecommendation(
                            ad_variant_id=aid,
                            element="video opening",
                            reference=best_seg["timestamp_range"],
                            proposed_change=(
                                f"Move the high-engagement segment ({best_seg['timestamp_range']}, "
                                f"{best_seg['cta_clicks']} CTA clicks) to the opening hook (00:00–00:03)."
                            ),
                            reason=(
                                f"Segment {best_seg['timestamp_range']} generated {best_seg['cta_clicks']} CTA clicks "
                                f"vs {first_seg['cta_clicks']} in the opening {first_seg['timestamp_range']}."
                            ),
                        )
                    )
                    break

        # 2. Peer benchmark creative inspiration
        if not recommendations and ref_deliv and ref_deliv.get("ad"):
            peer_ad = ref_deliv["ad"]
            peer_copy = (peer_ad.get("ad_copy") or "")[:140]
            recommendations.append(
                CreativeRecommendation(
                    ad_variant_id=relevant_ad_ids[0] if relevant_ad_ids else None,
                    element="opening hook and value proposition",
                    reference=f"{peer_ad['ad_id']} ({peer_ad.get('brand', 'peer')})",
                    proposed_change=(
                        f"Test adapting the peer creative cue from {peer_ad.get('brand', 'peer')} "
                        f"({peer_ad['ad_id']}: \"{peer_copy}\") for this campaign's audience."
                    ),
                    reason=f"Inspired by reference extract {ref_deliv['delivery']['delivery_id']}.",
                )
            )

        # 3. Storefront / crop / placement approval recommendations
        if not recommendations and spec.allow_top_crop_pct is not None:
            recommendations.append(
                CreativeRecommendation(
                    ad_variant_id=relevant_ad_ids[0] if relevant_ad_ids else None,
                    element="storefront image crop",
                    reference=f"top {spec.allow_top_crop_pct}% crop",
                    proposed_change=f"Ship the approved top {spec.allow_top_crop_pct}% crop to remove mismatched address text while preserving copy and CTA.",
                    reason="Signed placement clearance approves top-crop to satisfy location accuracy.",
                )
            )
        elif not recommendations and spec.required_creative_phrase:
            recommendations.append(
                CreativeRecommendation(
                    ad_variant_id=relevant_ad_ids[0] if relevant_ad_ids else None,
                    element="headline and visual cue",
                    reference=spec.required_creative_phrase,
                    proposed_change=f"Retain the approved '{spec.required_creative_phrase}' framing and CTA across refreshes.",
                    reason="Required by placement approval terms.",
                )
            )
        elif not recommendations and relevant_ads:
            # Inspect ad_limit reasons or copy/VLM
            top_ad = relevant_ads[0]
            vlm_note = None
            mpath = top_ad.get("media_path") or ""
            if mpath.lower().endswith((".jpg", ".jpeg", ".png")):
                vlm_note = _vlm_inspect_image(mpath, top_ad.get("ad_copy") or "", spec.question, trace_logger)
            recommendations.append(
                CreativeRecommendation(
                    ad_variant_id=top_ad["ad_id"],
                    element="creative copy and primary visual",
                    reference=top_ad["ad_id"],
                    proposed_change=vlm_note or (
                        f"Keep the core offer and CTA ('{top_ad.get('cta', 'Learn More')}') visible in the opening frame; "
                        f"test a clearer eligibility/qualification cue before the click."
                    ),
                    reason="Grounded in local asset metadata and delivery performance.",
                )
            )

    return recommendations, {
        "assets": asset_by_ad,
        "video_segments": vid_segments,
        "video_meta": video_meta,
    }
