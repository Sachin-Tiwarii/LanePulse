
import hashlib
import math

import networkx as nx

from app.config import AVERAGE_SPEED_KMH
from app.services.graph_service import get_graph, find_nearest_node


def stable_value(value):
    digest = hashlib.md5(str(value).encode()).hexdigest()
    return int(digest[:8], 16)


def edge_speed(edge, seed, time_bucket):
    length = max(1, float(edge.get("length", 1)))
    highway = edge.get("highway", "residential")

    if isinstance(highway, list):
        highway = highway[0]

    speed_limits = {
        "motorway": 65,
        "trunk": 55,
        "primary": 45,
        "secondary": 38,
        "tertiary": 32,
        "residential": 25,
        "service": 15,
        "unclassified": 25,
    }

    base_speed = float(
        speed_limits.get(highway, AVERAGE_SPEED_KMH)
    )

    road_id = f"{seed}-{edge.get('osmid', '')}-{length:.0f}"
    variation = stable_value(road_id) % 31

    congestion_wave = math.sin(
        (variation + time_bucket * 13) / 9
    )

    congestion = 1 + congestion_wave * 0.25

    estimated_speed = base_speed * congestion

    if variation % 5 == 0:
        estimated_speed *= 0.55

    return max(8, min(65, estimated_speed))


def prepare_dynamic_weights(graph, traffic_seed=1, elapsed_seconds=0):
    time_bucket = int(elapsed_seconds // 10)

    for u, v, key, data in graph.edges(keys=True, data=True):
        distance = max(1, float(data.get("length", 1)))

        speed = edge_speed(
            data,
            traffic_seed,
            time_bucket
        )

        travel_time = distance / (speed / 3.6)

        data["dynamic_cost"] = travel_time
        data["estimated_speed_kmh"] = speed

    return graph


def apply_congestion_penalties(
    graph,
    congested_edges=None,
    congestion_multiplier=1
):
    if not congested_edges:
        return graph

    congested_edges = {
        (u, v) for u, v in congested_edges
    }

    multiplier = max(
        1,
        float(congestion_multiplier)
    )

    for u, v, key, data in graph.edges(
        keys=True,
        data=True
    ):
        if (u, v) in congested_edges:
            data["dynamic_cost"] *= multiplier

    return graph


def get_route_geometry(graph, route_nodes):
    coordinates = []

    for index in range(len(route_nodes) - 1):
        start_node = route_nodes[index]
        end_node = route_nodes[index + 1]

        start_data = graph.nodes[start_node]
        end_data = graph.nodes[end_node]

        start_coordinate = [
            start_data["y"],
            start_data["x"]
        ]

        end_coordinate = [
            end_data["y"],
            end_data["x"]
        ]

        edge_options = graph.get_edge_data(
            start_node,
            end_node
        )

        if not edge_options:
            segment = [
                start_coordinate,
                end_coordinate
            ]
        else:
            best_edge = min(
                edge_options.values(),
                key=lambda edge: edge.get(
                    "dynamic_cost",
                    edge.get("length", float("inf"))
                )
            )

            geometry = best_edge.get("geometry")

            if geometry is not None:
                points = list(geometry.coords)

                first_point = [points[0][1], points[0][0]]
                last_point = [points[-1][1], points[-1][0]]

                if (
                    abs(first_point[0] - start_coordinate[0])
                    + abs(first_point[1] - start_coordinate[1])
                    >
                    abs(last_point[0] - start_coordinate[0])
                    + abs(last_point[1] - start_coordinate[1])
                ):
                    points.reverse()

                segment = [
                    [point[1], point[0]]
                    for point in points
                ]
            else:
                segment = [
                    start_coordinate,
                    end_coordinate
                ]

        if coordinates:
            coordinates.extend(segment[1:])
        else:
            coordinates.extend(segment)

    if len(route_nodes) == 1:
        node = graph.nodes[route_nodes[0]]
        coordinates = [[node["y"], node["x"]]]

    return coordinates


def get_intersections(graph, route_nodes):
    undirected_graph = graph.to_undirected()
    intersections = []

    for node in route_nodes[1:-1]:
        degree = undirected_graph.degree(node)

        if degree >= 3:
            node_data = graph.nodes[node]

            intersections.append({
                "intersection_id": str(node),
                "route_order": len(intersections) + 1,
                "latitude": node_data["y"],
                "longitude": node_data["x"],
                "road_connections": degree
            })

    return intersections


def calculate_route(
    start_lat,
    start_lon,
    end_lat,
    end_lon,
    traffic_seed=1,
    elapsed_seconds=0,
    congested_edges=None,
    congestion_multiplier=1
):
    graph = get_graph()

    start_node = find_nearest_node(
        start_lat,
        start_lon
    )

    end_node = find_nearest_node(
        end_lat,
        end_lon
    )

    prepare_dynamic_weights(
        graph,
        traffic_seed,
        elapsed_seconds
    )

    apply_congestion_penalties(
        graph,
        congested_edges,
        congestion_multiplier
    )

    try:
        route_nodes = nx.shortest_path(
            graph,
            source=start_node,
            target=end_node,
            weight="dynamic_cost",
            method="dijkstra"
        )

        distance_meters = nx.shortest_path_length(
            graph,
            source=start_node,
            target=end_node,
            weight="length"
        )

        estimated_duration_seconds = nx.shortest_path_length(
            graph,
            source=start_node,
            target=end_node,
            weight="dynamic_cost"
        )

    except nx.NetworkXNoPath:
        raise ValueError(
            "No road route found between these locations."
        )

    coordinates = get_route_geometry(
        graph,
        route_nodes
    )

    intersections = get_intersections(
        graph,
        route_nodes
    )

    start_data = graph.nodes[start_node]
    end_data = graph.nodes[end_node]

    return {
        "distance_meters": round(distance_meters, 2),
        "distance_km": round(distance_meters / 1000, 2),
        "estimated_duration_seconds": round(
            estimated_duration_seconds
        ),
        "estimated_duration_minutes": round(
            estimated_duration_seconds / 60, 2
        ),
        "route_coordinates": coordinates,
        "route_nodes": route_nodes,
        "intersections": intersections,
        "intersection_count": len(intersections),
        "start_node": str(start_node),
        "end_node": str(end_node),
        "start_latitude": start_data["y"],
        "start_longitude": start_data["x"],
        "destination_latitude": end_data["y"],
        "destination_longitude": end_data["x"],
        "routing_mode": "traffic_aware_simulation"
    }
