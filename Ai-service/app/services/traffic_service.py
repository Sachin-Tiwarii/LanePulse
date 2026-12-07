
import math
import random


def analyze_traffic(vehicle_count: int):
    vehicle_count = max(0, int(vehicle_count))

    if vehicle_count <= 8:
        density, index, speed = "low", 20, 42
    elif vehicle_count <= 20:
        density, index, speed = "medium", 55, 28
    else:
        density, index, speed = "high", 85, 14

    return {
        "vehicle_count": vehicle_count,
        "density": density,
        "congestion_index": index,
        "estimated_road_speed_kmh": speed,
        "source": "algorithmically_generated_demo_traffic",
        "is_simulated": True
    }


def generate_traffic_snapshot(
    seed,
    elapsed_seconds,
    segment_count,
    incident_active=False,
    incident_segment=2
):
    rng = random.Random(
        int(seed) + int(elapsed_seconds // 5)
    )

    phase = (elapsed_seconds / 22.0) + (seed % 17)

    profiles = []
    speeds = []
    total_vehicles = 0

    segment_count = max(
        1,
        min(5, int(segment_count or 1))
    )

    incident_segment = max(
        1,
        min(segment_count, int(incident_segment or 1))
    )

    for index in range(segment_count):
        wave = math.sin(phase + index * 1.37)

        rush_factor = (
            1.0
            + 0.28 * math.sin(
                elapsed_seconds / 45.0 + index
            )
        )

        count = max(
            2,
            min(
                48,
                int(
                    (15 + wave * 10) * rush_factor
                    + rng.randint(-3, 3)
                )
            )
        )

        analysis = analyze_traffic(count)

        speed = max(
            10,
            min(
                48,
                analysis["estimated_road_speed_kmh"]
                + rng.randint(-4, 4)
            )
        )

        is_incident_segment = (
            incident_active
            and index + 1 == incident_segment
        )

        if is_incident_segment:
            count = max(count, 38)
            speed = 8
            density = "high"
            congestion_index = 95
        else:
            density = analysis["density"]
            congestion_index = analysis["congestion_index"]

        profiles.append({
            "segment": index + 1,
            "vehicle_count": count,
            "density": density,
            "congestion_index": congestion_index,
            "average_speed_kmh": speed,
            "incident": is_incident_segment
        })

        speeds.append(speed)
        total_vehicles += count

    average_speed = sum(speeds) / len(speeds)

    overall_density = (
        "high" if max(
            profile["vehicle_count"] for profile in profiles
        ) > 20
        else "medium" if max(
            profile["vehicle_count"] for profile in profiles
        ) > 8
        else "low"
    )

    return {
        "vehicle_count": total_vehicles,
        "density": overall_density,
        "congestion_index": round(
            sum(
                profile["congestion_index"]
                for profile in profiles
            ) / len(profiles)
        ),
        "average_speed_kmh": round(average_speed, 1),
        "segments": profiles,
        "source": "algorithmically_generated_demo_traffic",
        "is_simulated": True,
        "incident_active": incident_active,
        "incident_segment": (
            incident_segment if incident_active else None
        ),
        "updated_at_elapsed_seconds": round(
            elapsed_seconds, 1
        )
    }
