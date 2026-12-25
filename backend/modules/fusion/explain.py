"""
SpillSentinel Structured Explainability Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Generates objective, evidence-based "WHY THIS VESSEL?" explanations
based strictly on computed mathematical metrics without asserting legal liability.
"""

from typing import Any, Dict, List, Optional


def generate_candidate_explanation(
    vessel_name: str,
    vessel_type: str,
    scores: Dict[str, float],
    details: Dict[str, Any],
    counterfactual_details: Dict[str, Any],
    anomaly_flags: List[str],
    rank: int
) -> str:
    """
    Constructs a structured, human-interpretable explanation
    summarizing factor evidence and attribution compatibility.
    """
    s_spat = scores.get("spatial_score", 0.0)
    s_temp = scores.get("temporal_score", 0.0)
    s_traj = scores.get("trajectory_score", 0.0)
    s_behav = scores.get("behavioral_score", 0.0)
    s_cf = scores.get("counterfactual_score", 0.0)
    s_final = scores.get("final_score", 0.0)

    min_dist = details.get("min_distance_km", "N/A")
    delta_t = details.get("time_delta_to_peak_hours", "N/A")
    traj_analysis = details.get("trajectory_analysis", {})
    cog_diff = traj_analysis.get("cog_diff_deg", "N/A")
    sog = traj_analysis.get("sog_knots", "N/A")

    iou = counterfactual_details.get("iou", 0.0)
    cent_dist = counterfactual_details.get("centroid_distance_km", "N/A")

    anomaly_str = "; ".join(anomaly_flags) if anomaly_flags else "None observed"

    lines = [
        f"WHY THIS VESSEL? (Rank #{rank}: {vessel_name} - {vessel_type})",
        f"• Spatial proximity to origin: {s_spat:.2f} ({min_dist} km from probability peak)",
        f"• Temporal alignment: {s_temp:.2f} (closest approach {delta_t}h from estimated release peak)",
        f"• Trajectory consistency: {s_traj:.2f} (course diff {cog_diff}° vs slick axis, SOG {sog} kts)",
        f"• Behavioral / contextual indicators: {s_behav:.2f} ({anomaly_str})",
        f"• Counterfactual footprint compatibility: {s_cf:.2f} (IoU: {iou:.3f}, centroid separation: {cent_dist} km)",
        f"• Attribution Compatibility Score: {s_final:.4f} (scale: 0.0000 - 1.0000)",
        ""
    ]

    # Objective investigative assessment using explicit prototype interpretation thresholds
    # (Note: These thresholds are prototype heuristic interpretation boundaries, not scientifically calibrated certainties)
    if rank == 1 and s_final >= 0.70:
        assessment = (
            f"[Prototype Interpretation Threshold: High Compatibility (Score >= 0.70)] "
            f"Highest attribution compatibility based on the available evidence. "
            f"The vessel was in close spatio-temporal alignment with the inferred discharge window, "
            f"and forward Lagrangian counterfactual simulation demonstrates footprint convergence "
            f"with the observed slick (IoU {iou:.3f}, centroid separation {cent_dist} km)."
        )
        if anomaly_flags:
            assessment += f" Anomalous navigational indicators ({anomaly_str}) further support priority investigative review."
    elif s_final >= 0.55:
        assessment = (
            f"[Prototype Interpretation Threshold: Moderate Compatibility (0.55 <= Score < 0.70)] "
            f"Moderate attribution compatibility. The vessel operated within regional reachability of the "
            f"origin sector near the release window, but forward counterfactual simulation demonstrates "
            f"divergence from the observed slick footprint (centroid separation {cent_dist} km, IoU {iou:.3f})."
        )
    else:
        assessment = (
            f"[Prototype Interpretation Threshold: Low Compatibility (Score < 0.55)] "
            f"No sufficiently supported attribution. Computed spatio-temporal and counterfactual evidence "
            f"exhibits substantial divergence from the physical spill footprint ({cent_dist} km separation), "
            f"inconsistent with a plausible discharge source."
        )

    lines.append(f"Investigative Synthesis: {assessment}")
    lines.append("Disclaimer: Attribution Compatibility Scores are relative prototype ranking metrics and do not assert legal liability.")
    return "\n".join(lines)

