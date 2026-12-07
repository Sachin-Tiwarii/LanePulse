
import time
import math
import random

from uuid import uuid4

from app.services.routing_service import calculate_route
from app.services.signal_service import (
    create_signal_plan,
    release_signal
)
from app.services.traffic_service import (
    generate_traffic_snapshot
)

_simulations = {}

SECONDS_PER_ROUTE_MINUTE = 10
MIN_SIMULATION_SECONDS = 45
MAX_SIMULATION_SECONDS = 240

REROUTE_IMPROVEMENT_THRESHOLD = 0.15
REROUTE_COOLDOWN_SECONDS = 15

DEMO_INCIDENT_AFTER_SECONDS = 12
DEMO_CONGESTION_MULTIPLIER = 50


def calculate_distance(point_a, point_b):
    lat1, lon1 = map(math.radians, point_a)
    lat2, lon2 = map(math.radians, point_b)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    value = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 6371000 * 2 * math.atan2(
        math.sqrt(value),
        math.sqrt(max(0, 1 - value))
    )


def route_metrics(coords):
    segments = []
    total = 0.0

    for index in range(len(coords) - 1):
        distance = calculate_distance(
            coords[index],
            coords[index + 1]
        )

        segments.append(distance)
        total += distance

    return segments, total


def position_at_distance(coords, segments, target):
    if not coords:
        return None

    travelled = 0.0

    for index, length in enumerate(segments):
        if travelled + length >= target:
            ratio = (
                (target - travelled) / length
                if length else 0
            )

            return [
                coords[index][0] + (
                    coords[index + 1][0] - coords[index][0]
                ) * ratio,
                coords[index][1] + (
                    coords[index + 1][1] - coords[index][1]
                ) * ratio
            ]

        travelled += length

    return list(coords[-1])


def distance_along_route(coords, segments, target_point):
    best_distance = 0.0
    best_gap = float("inf")
    travelled = 0.0

    for index, length in enumerate(segments):
        a = coords[index]
        b = coords[index + 1]

        lat_scale = 111000
        lon_scale = (
            111000 * math.cos(
                math.radians(target_point[0])
            )
        )

        ax = (a[1] - target_point[1]) * lon_scale
        ay = (a[0] - target_point[0]) * lat_scale

        bx = (b[1] - target_point[1]) * lon_scale
        by = (b[0] - target_point[0]) * lat_scale

        dx = bx - ax
        dy = by - ay

        denominator = dx * dx + dy * dy

        t = (
            max(
                0.0,
                min(
                    1.0,
                    -(ax * dx + ay * dy) / denominator
                )
            )
            if denominator else 0.0
        )

        gap = math.hypot(
            ax + t * dx,
            ay + t * dy
        )

        if gap < best_gap:
            best_gap = gap
            best_distance = travelled + length * t

        travelled += length

    return best_distance


def choose_priority_intersections(
    intersections,
    total_distance,
    coords,
    segments
):
    if not intersections or total_distance <= 0:
        return []

    count = (
        min(3, max(2, round(total_distance / 1800)))
        if len(intersections) >= 2 else 1
    )

    indexed = []

    for item in intersections:
        point = [
            float(item["latitude"]),
            float(item["longitude"])
        ]

        indexed.append((
            distance_along_route(
                coords,
                segments,
                point
            ),
            item
        ))

    indexed.sort(key=lambda pair: pair[0])

    selected = []

    for slot in range(count):
        target = (
            total_distance * (slot + 1) / (count + 1)
        )

        candidate = min(
            indexed,
            key=lambda pair: abs(pair[0] - target)
        )

        if candidate not in selected:
            selected.append(candidate)

    if len(selected) < count:
        for candidate in indexed:
            if candidate not in selected:
                selected.append(candidate)

            if len(selected) >= count:
                break

    selected.sort(key=lambda pair: pair[0])

    output = []

    for order, (distance, item) in enumerate(
        selected,
        start=1
    ):
        output.append({
            **item,
            "priority_order": order,
            "distance_from_start_meters": round(
                distance, 1
            )
        })

    return output


def refresh_simulation(session):
    now = time.time()

    elapsed = max(
        0,
        now - session["started_at"]
    )

    route_fraction = min(
        1.0,
        elapsed / max(1, session["duration_seconds"])
    )

    progress_start = session.get("progress_start", 0)

    progress = (
        progress_start
        + route_fraction * (100 - progress_start)
    )

    session["progress"] = round(
        min(100.0, progress),
        2
    )

    session["travelled_meters"] = (
        session["total_distance"] * route_fraction
    )

    if route_fraction >= 1:
        session["status"] = "completed"
        session["progress"] = 100.0
        session["travelled_meters"] = session["total_distance"]

    return session


def traffic_for_session(session):
    elapsed = time.time() - session["simulation_started_at"]

    return generate_traffic_snapshot(
        session["traffic_seed"],
        elapsed,
        session["route_segments"],
        incident_active=session["incident_active"],
        incident_segment=session["incident_segment"]
    )


def get_simulation(session_id):
    session = _simulations.get(session_id)

    if not session:
        raise ValueError("Simulation session not found.")

    refresh_simulation(session)

    travelled = session["travelled_meters"]

    remaining = max(
        0.0,
        session["total_distance"] - travelled
    )

    position = position_at_distance(
        session["route_coordinates"],
        session["segment_distances"],
        travelled
    )

    traffic = traffic_for_session(session)

    average_speed = max(
        8.0,
        traffic["average_speed_kmh"]
    )

    destination_eta = (
        remaining / 1000 / average_speed * 3600
    )

    signals = []
    next_signal = None

    for signal in session["priority_intersections"]:
        distance = (
            signal["distance_from_start_meters"]
            - travelled
        )

        if distance < -35:
            state = "NORMAL_CYCLE"
            lifecycle = "restored"
        elif distance <= 120:
            state = "GREEN"
            lifecycle = "priority_green"
        elif distance <= 350:
            state = "PREPARE"
            lifecycle = "preparing"
        else:
            state = "NORMAL_CYCLE"
            lifecycle = "waiting"

        traffic_segments = traffic["segments"]

        item = {
            **signal,
            "distance_remaining_meters": round(
                max(0, distance), 1
            ),
            "eta_seconds": round(
                max(0, distance) / (average_speed / 3.6),
                1
            ),
            "signal_state": state,
            "lifecycle": lifecycle,
            "traffic": traffic_segments[
                (signal["priority_order"] - 1)
                % len(traffic_segments)
            ]
        }

        signals.append(item)

        if next_signal is None and distance >= -35:
            next_signal = item

    if session["status"] == "completed":
        signals = [
            {
                **signal,
                "signal_state": "NORMAL_CYCLE",
                "lifecycle": "restored"
            }
            for signal in signals
        ]

        next_signal = None

    elapsed = time.time() - session["simulation_started_at"]

    return {
        "session_id": session_id,
        "status": session["status"],
        "progress": session["progress"],
        "current_position": position,
        "distance_travelled_meters": round(
            session["accumulated_distance"]
            + travelled,
            1
        ),
        "distance_remaining_meters": round(
            remaining, 1
        ),
        "destination_eta_seconds": round(
            destination_eta, 1
        ),
        "destination_eta_minutes": round(
            destination_eta / 60, 1
        ),
        "total_intersections": len(
            session["intersections"]
        ),
        "priority_intersections": signals,
        "priority_signal_count": len(signals),
        "crossed_intersections": sum(
            1 for signal in signals
            if signal["lifecycle"] == "restored"
        ),
        "remaining_intersections": sum(
            1 for signal in signals
            if signal["lifecycle"] != "restored"
        ),
        "next_intersection": next_signal,
        "traffic": traffic,
        "destination_reached": (
            session["status"] == "completed"
        ),
        "duration_seconds": round(
            session["duration_seconds"], 1
        ),
        "elapsed_seconds": round(
            elapsed, 1
        ),
        "route_coordinates": session["route_coordinates"],
        "route_changed": session["route_changed"],
        "reroute_count": session["reroute_count"],
        "last_reroute_reason": session["last_reroute_reason"],
        "incident_active": session["incident_active"],
        "simulation_source": "algorithmically_generated_demo_traffic"
    }


def start_simulation(route):
    coords = route.get("route_coordinates") or []

    if len(coords) < 2:
        raise ValueError(
            "A valid road route is required to start simulation."
        )

    segment_distances, total_distance = route_metrics(coords)

    if total_distance <= 0:
        raise ValueError(
            "Route distance must be greater than zero."
        )

    intersections = route.get("intersections") or []

    priority_intersections = choose_priority_intersections(
        intersections,
        total_distance,
        coords,
        segment_distances
    )

    estimated_minutes = float(
        route.get("estimated_duration_minutes") or 1
    )

    duration = max(
        MIN_SIMULATION_SECONDS,
        min(
            MAX_SIMULATION_SECONDS,
            estimated_minutes * SECONDS_PER_ROUTE_MINUTE
        )
    )

    session_id = str(uuid4())
    now = time.time()

    route_nodes = route.get("route_nodes") or []

    _simulations[session_id] = {
        "session_id": session_id,
        "route": route,
        "route_coordinates": coords,
        "route_nodes": route_nodes,
        "route_segments": len(segment_distances),
        "segment_distances": segment_distances,
        "total_distance": total_distance,
        "accumulated_distance": 0.0,
        "intersections": intersections,
        "priority_intersections": priority_intersections,
        "destination_latitude": route["destination_latitude"],
        "destination_longitude": route["destination_longitude"],
        "traffic_seed": random.randint(1, 1000000),
        "progress": 0.0,
        "progress_start": 0.0,
        "travelled_meters": 0.0,
        "status": "in_progress",
        "started_at": now,
        "simulation_started_at": now,
        "duration_seconds": duration,
        "last_reroute_at": 0,
        "reroute_count": 0,
        "route_changed": False,
        "last_reroute_reason": None,
        "incident_active": False,
        "incident_triggered": False,
        "incident_segment": 2,
        "incident_edges": []
    }

    return get_simulation(session_id)


def route_matches_original_suffix(new_nodes, old_nodes):
    if not new_nodes or not old_nodes:
        return False

    for index in range(len(old_nodes)):
        if old_nodes[index:] == new_nodes:
            return True

    return False


def dynamic_reroute(session_id):
    session = _simulations.get(session_id)

    if not session:
        raise ValueError("Simulation session not found.")

    refresh_simulation(session)

    if session["status"] == "completed":
        raise ValueError(
            "Cannot reroute because the destination has been reached."
        )

    now = time.time()

    if (
        now - session["last_reroute_at"]
        < REROUTE_COOLDOWN_SECONDS
    ):
        return {
            "rerouted": False,
            "route_changed": False,
            "reason": "Rerouting cooldown is active.",
            "reroute_count": session["reroute_count"],
            "simulation": get_simulation(session_id)
        }

    current = position_at_distance(
        session["route_coordinates"],
        session["segment_distances"],
        session["travelled_meters"]
    )

    if not current:
        raise ValueError(
            "Current vehicle position is unavailable."
        )

    elapsed = now - session["simulation_started_at"]

    if (
        elapsed >= DEMO_INCIDENT_AFTER_SECONDS
        and not session["incident_active"]
    ):
        session["incident_active"] = True
        session["incident_edges"] = [
            (u, v)
            for u, v in zip(
                session["route_nodes"][:-1],
                session["route_nodes"][1:]
            )
        ]

    traffic = traffic_for_session(session)

    current_remaining = max(
        0,
        session["total_distance"]
        - session["travelled_meters"]
    )

    current_eta = (
        current_remaining
        / 1000
        / max(8, traffic["average_speed_kmh"])
        * 3600
    )

    new_route = calculate_route(
        start_lat=current[0],
        start_lon=current[1],
        end_lat=session["destination_latitude"],
        end_lon=session["destination_longitude"],
        traffic_seed=session["traffic_seed"],
        elapsed_seconds=elapsed,
        congested_edges=(
            session["incident_edges"]
            if session["incident_active"] else None
        ),
        congestion_multiplier=(
            DEMO_CONGESTION_MULTIPLIER
            if session["incident_active"] else 1
        )
    )

    new_nodes = new_route.get("route_nodes") or []
    old_nodes = session["route_nodes"]

    same_original_route = route_matches_original_suffix(
        new_nodes,
        old_nodes
    )

    route_is_different = (
        bool(new_nodes)
        and bool(old_nodes)
        and not same_original_route
    )

    new_eta = float(
        new_route["estimated_duration_seconds"]
    )

    improvement = (
        (current_eta - new_eta) / current_eta
        if current_eta > 0 else 0
    )

    demo_incident_reroute = (
        session["incident_active"]
        and not session["incident_triggered"]
        and route_is_different
    )

    normal_reroute = (
        improvement >= REROUTE_IMPROVEMENT_THRESHOLD
        and route_is_different
    )

    if not demo_incident_reroute and not normal_reroute:
        session["last_reroute_at"] = now

        return {
            "rerouted": False,
            "route_changed": False,
            "reason": (
                "Simulated congestion is active, but no alternative "
                "road path was found."
                if session["incident_active"]
                else "Current route is still competitive."
            ),
            "current_route_eta_seconds": round(
                current_eta, 1
            ),
            "alternative_route_eta_seconds": round(
                new_eta, 1
            ),
            "reroute_count": session["reroute_count"],
            "simulation": get_simulation(session_id)
        }

    coords = new_route.get("route_coordinates") or []

    if len(coords) < 2:
        raise ValueError(
            "Alternative route could not be generated."
        )

    if calculate_distance(current, coords[0]) > 1:
        coords.insert(0, current)

    segment_distances, total_distance = route_metrics(coords)

    if total_distance <= 0:
        raise ValueError(
            "Alternative route has an invalid distance."
        )

    intersections = new_route.get("intersections") or []

    priority_intersections = choose_priority_intersections(
        intersections,
        total_distance,
        coords,
        segment_distances
    )

    progress_before_reroute = session["progress"]

    session["accumulated_distance"] += session["travelled_meters"]

    duration = max(
        MIN_SIMULATION_SECONDS,
        min(
            MAX_SIMULATION_SECONDS,
            new_eta * SECONDS_PER_ROUTE_MINUTE / 60
        )
    )

    new_route["route_coordinates"] = coords

    session["route"] = new_route
    session["route_coordinates"] = coords
    session["route_nodes"] = new_nodes
    session["segment_distances"] = segment_distances
    session["route_segments"] = len(segment_distances)
    session["total_distance"] = total_distance
    session["intersections"] = intersections
    session["priority_intersections"] = priority_intersections
    session["started_at"] = now
    session["duration_seconds"] = duration
    session["progress_start"] = progress_before_reroute
    session["progress"] = progress_before_reroute
    session["travelled_meters"] = 0.0
    session["last_reroute_at"] = now
    session["reroute_count"] += 1
    session["route_changed"] = True
    session["incident_triggered"] = (
        session["incident_active"]
    )

    session["last_reroute_reason"] = (
        "Simulated heavy congestion detected on the original route. "
        "A different road route was activated."
        if demo_incident_reroute
        else "A faster alternative route was found under simulated traffic conditions."
    )

    return {
        "rerouted": True,
        "route_changed": True,
        "reason": session["last_reroute_reason"],
        "reroute_count": session["reroute_count"],
        "time_saved_seconds": round(
            max(0, current_eta - new_eta), 1
        ),
        "current_route_eta_seconds": round(
            current_eta, 1
        ),
        "alternative_route_eta_seconds": round(
            new_eta, 1
        ),
        "route": new_route,
        "route_coordinates": coords,
        "last_reroute_reason": session["last_reroute_reason"],
        "simulation": get_simulation(session_id)
    }


def plan_current_signal(
    session_id,
    vehicle_count=0,
    ambulance_eta_seconds=5,
    crossing_distance_meters=25,
    ambulance_speed_kmh=20,
    approach_name="Emergency vehicle approach"
):
    simulation = get_simulation(session_id)

    intersection = simulation["next_intersection"]

    if not intersection:
        raise ValueError(
            "There are no remaining priority intersections."
        )

    count = (
        vehicle_count
        or intersection["traffic"]["vehicle_count"]
    )

    return create_signal_plan(
        intersection_id=intersection["intersection_id"],
        vehicle_count=count,
        ambulance_eta_seconds=intersection["eta_seconds"],
        crossing_distance_meters=crossing_distance_meters,
        ambulance_speed_kmh=ambulance_speed_kmh,
        approach_name=approach_name
    )


def complete_current_intersection(session_id):
    simulation = get_simulation(session_id)

    intersection = simulation["next_intersection"]

    if not intersection:
        raise ValueError(
            "No remaining priority intersection to clear."
        )

    return {
        "signal_release": release_signal(
            intersection["intersection_id"]
        ),
        "simulation": simulation,
        "message": (
            "Signal returned to its normal simulated cycle."
        )
    }
