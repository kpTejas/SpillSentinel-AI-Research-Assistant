"""
SpillSentinel Multi-Criteria Evidence Fusion Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Fuses Phase 5 multi-factor scores with forward counterfactual footprint compatibility:
1. Spatial Proximity: w = 0.245 (35% x 0.70)
2. Temporal Alignment: w = 0.210 (30% x 0.70)
3. Trajectory Consistency: w = 0.140 (20% x 0.70)
4. Behavioral Anomalies: w = 0.105 (15% x 0.70)
5. Counterfactual Compatibility: w = 0.300 (30%)
Total Weight Sum = 1.000
"""

from typing import Any, Dict, List, Optional, Tuple
from modules.fusion.explain import generate_candidate_explanation
from shared.schemas import (
    AISVesselCandidate,
    CandidateComparison,
    FactorEvidence,
    FusionStage,
    RankedAttribution
)


WEIGHT_SPATIAL: float = 0.245
WEIGHT_TEMPORAL: float = 0.210
WEIGHT_TRAJECTORY: float = 0.140
WEIGHT_BEHAVIORAL: float = 0.105
WEIGHT_COUNTERFACTUAL: float = 0.300

FUSION_WEIGHTS = {
    "spatial": WEIGHT_SPATIAL,
    "temporal": WEIGHT_TEMPORAL,
    "trajectory": WEIGHT_TRAJECTORY,
    "behavioral": WEIGHT_BEHAVIORAL,
    "counterfactual": WEIGHT_COUNTERFACTUAL
}


def fuse_candidate_evidence(
    candidates: List[AISVesselCandidate],
    comparisons: Dict[str, CandidateComparison]
) -> Tuple[List[AISVesselCandidate], FusionStage]:
    """
    Fuses Phase 5 candidate scores with counterfactual compatibility metrics.
    Re-computes final ranking, calculates exact factor contributions,
    and produces structured explainability narratives.
    """
    ranked_attributions: List[RankedAttribution] = []

    for cand in candidates:
        comp = comparisons.get(cand.id)
        s_cf = comp.compatibility_score if comp and comp.compatibility_score is not None else 0.0

        scores_obj = cand.scores
        if scores_obj is None:
            continue

        s_spat = scores_obj.spatial_score
        s_temp = scores_obj.temporal_score
        s_traj = scores_obj.trajectory_score
        s_behav = scores_obj.behavioral_score

        # Compute exact weighted sum: sum(weight * raw factor score)
        exact_sum = (
            WEIGHT_SPATIAL * s_spat +
            WEIGHT_TEMPORAL * s_temp +
            WEIGHT_TRAJECTORY * s_traj +
            WEIGHT_BEHAVIORAL * s_behav +
            WEIGHT_COUNTERFACTUAL * s_cf
        )
        final_score = round(max(0.0, min(1.0, exact_sum)), 4)

        # Factor point contributions (weight * raw_score)
        c_spat = round(WEIGHT_SPATIAL * s_spat, 4)
        c_temp = round(WEIGHT_TEMPORAL * s_temp, 4)
        c_traj = round(WEIGHT_TRAJECTORY * s_traj, 4)
        c_behav = round(WEIGHT_BEHAVIORAL * s_behav, 4)
        # Reconcile any sub-millipoint rounding residual on the counterfactual component
        # so that sum(factor_contributions) reproduces final_score exactly
        c_cf = round(final_score - (c_spat + c_temp + c_traj + c_behav), 4)

        # Update scores structure
        scores_obj.counterfactual_score = round(s_cf, 4)
        scores_obj.weights = FUSION_WEIGHTS
        scores_obj.factor_contributions = {
            "spatial": c_spat,
            "temporal": c_temp,
            "trajectory": c_traj,
            "behavioral": c_behav,
            "counterfactual": c_cf
        }

        # Update candidate attributes
        cand.counterfactual = comp
        cand.final_score = final_score
        cand.score = final_score  # preserve backward compatibility

    # Sort descending by final fused score
    candidates.sort(key=lambda v: v.final_score if v.final_score is not None else 0.0, reverse=True)

    # Assign final sequential ranks and generate structured explanations
    for rank_idx, cand in enumerate(candidates, start=1):
        cand.final_rank = rank_idx
        cand.rank = rank_idx

        comp = comparisons.get(cand.id)
        cf_details = {
            "iou": comp.iou if comp else 0.0,
            "centroid_distance_km": comp.centroid_distance_km if comp else None
        }

        scores_map = {
            "spatial_score": cand.scores.spatial_score if cand.scores else 0.0,
            "temporal_score": cand.scores.temporal_score if cand.scores else 0.0,
            "trajectory_score": cand.scores.trajectory_score if cand.scores else 0.0,
            "behavioral_score": cand.scores.behavioral_score if cand.scores else 0.0,
            "counterfactual_score": cand.scores.counterfactual_score if cand.scores else 0.0,
            "final_score": cand.final_score or 0.0
        }

        explanation_text = generate_candidate_explanation(
            vessel_name=cand.name,
            vessel_type=cand.vessel_type,
            scores=scores_map,
            details=cand.scores.details if cand.scores else {},
            counterfactual_details=cf_details,
            anomaly_flags=cand.scores.anomaly_flags if cand.scores else [],
            rank=rank_idx
        )
        cand.explanation = explanation_text

        # Build evidence list for FusionStage
        evidence_items = [
            FactorEvidence(
                factor_name="Spatial Proximity",
                weight=WEIGHT_SPATIAL,
                score=scores_map["spatial_score"],
                contribution=cand.scores.factor_contributions.get("spatial", 0.0),
                reasoning=f"Separation of {cand.scores.details.get('min_distance_km', 'N/A')} km from origin peak"
            ),
            FactorEvidence(
                factor_name="Temporal Alignment",
                weight=WEIGHT_TEMPORAL,
                score=scores_map["temporal_score"],
                contribution=cand.scores.factor_contributions.get("temporal", 0.0),
                reasoning=f"Offset of {cand.scores.details.get('time_delta_to_peak_hours', 'N/A')}h from estimated release peak"
            ),
            FactorEvidence(
                factor_name="Trajectory Consistency",
                weight=WEIGHT_TRAJECTORY,
                score=scores_map["trajectory_score"],
                contribution=cand.scores.factor_contributions.get("trajectory", 0.0),
                reasoning=f"Course alignment with slick axis and {cand.speed_knots} kts underway speed"
            ),
            FactorEvidence(
                factor_name="Behavioral / Contextual",
                weight=WEIGHT_BEHAVIORAL,
                score=scores_map["behavioral_score"],
                contribution=cand.scores.factor_contributions.get("behavioral", 0.0),
                reasoning="; ".join(cand.scores.anomaly_flags) if cand.scores.anomaly_flags else "Standard navigation"
            ),
            FactorEvidence(
                factor_name="Counterfactual Footprint Compatibility",
                weight=WEIGHT_COUNTERFACTUAL,
                score=scores_map["counterfactual_score"],
                contribution=cand.scores.factor_contributions.get("counterfactual", 0.0),
                reasoning=f"Forward drift IoU: {cf_details['iou']:.3f}, centroid separation: {cf_details['centroid_distance_km']} km"
            )
        ]

        ranked_attributions.append(
            RankedAttribution(
                candidate_id=cand.id,
                vessel_name=cand.name,
                vessel_type=cand.vessel_type,
                overall_confidence=cand.final_score or 0.0,
                attribution_compatibility_score=cand.final_score or 0.0,
                rank=rank_idx,
                evidence=evidence_items,
                counterfactual_summary=cf_details,
                explanation=explanation_text
            )
        )

    # Primary attribution summary
    if ranked_attributions:
        top_cand = ranked_attributions[0]
        primary_str = f"{top_cand.vessel_name} (Rank #1, Attribution Compatibility Score: {top_cand.overall_confidence:.4f})"
        summary_str = (
            f"Multi-factor evidence fusion and forward counterfactual simulation identified "
            f"{top_cand.vessel_name} as the highest-ranking candidate with an Attribution Compatibility Score of "
            f"{top_cand.overall_confidence:.4f}. Evaluated across {len(candidates)} candidates using Lagrangian forward advection."
        )
    else:
        primary_str = "None"
        summary_str = "No candidates available for attribution."

    fusion_stage = FusionStage(
        stage="fusion",
        status="computed",
        ranked_attributions=ranked_attributions,
        weights=FUSION_WEIGHTS,
        primary_attribution=primary_str,
        investigation_summary=summary_str
    )

    return candidates, fusion_stage
