import math
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from nav_msgs.msg import Odometry
from std_msgs.msg import String
from assemblyscout_physical.digital_twin import DigitalTwin, RouteProgress, project_near_route
from assemblyscout_physical.twin_scene import shorten_first_station_curve, close_return_to_start


def test_station_landmark_is_bounded_and_only_applied_once():
    class MockTwin:
        corrected_stations = set()
        last_mapped = (.80, .40, math.pi/2)
        last_displacement = (.45, .5, 0.0)
        last_odom_received = 10.0
        map_dx = map_dy = map_yaw = 0.0
        def get_clock(self): return SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=10_000_000_000))
        def get_logger(self): return SimpleNamespace(info=lambda x: None, warning=lambda x: None)
        def get_parameter(self, name): return SimpleNamespace(value=0.0)
    twin = MockTwin()
    status = String(data='{"celda": 1, "fase": "parada"}')
    DigitalTwin.station_observation(twin, status)
    assert abs(twin.map_dx-.025) < 1e-8
    assert abs(twin.map_dy-.0125) < 1e-8
    DigitalTwin.station_observation(twin, status)
    assert abs(twin.map_dx-.025) < 1e-8


def test_twin_curve_shortened_without_moving_stations_or_first_marker():
    sdf = Path(__file__).resolve().parents[2] / 'robot_description/worlds/inspection_cell.sdf'
    world = ET.parse(sdf).getroot().find('world')
    route = world.find("model[@name='route_markings']")
    marker = route.find("./link/visual[@name='stop_cell_1']/pose").text
    station = world.find("model[@name='station_1']/pose").text
    curve = route.find("./link/visual[@name='route_curva_salida_celda_1_3']/pose")
    before = float(curve.text.split()[1])
    shorten_first_station_curve(route)
    after = float(curve.text.split()[1])
    assert abs(after - (.45 + (before-.45)*.5)) < 1e-7
    assert route.find("./link/visual[@name='stop_cell_1']/pose").text == marker
    assert world.find("model[@name='station_1']/pose").text == station


def test_twin_return_ends_at_start_and_curve_stays_connected():
    sdf = Path(__file__).resolve().parents[2] / 'robot_description/worlds/inspection_cell.sdf'
    route = ET.parse(sdf).getroot().find("world/model[@name='route_markings']")
    shorten_first_station_curve(route)
    close_return_to_start(route)
    segments = []
    for visual in route.findall('./link/visual'):
        if not visual.get('name', '').startswith('route_'):
            continue
        pose = list(map(float, visual.findtext('pose').split()))
        length = float(visual.findtext('geometry/box/size').split()[0])
        dx, dy = length*math.cos(pose[5])/2, length*math.sin(pose[5])/2
        segments.append(((pose[0]-dx, pose[1]-dy), (pose[0]+dx, pose[1]+dy)))
    assert math.dist(segments[0][0], segments[-1][1]) < 1e-6
    assert max(math.dist(a[1], b[0]) for a, b in zip(segments, segments[1:])) < .025


def test_first_station_exit_keeps_clearance_from_scene_obstacles():
    sdf = Path(__file__).resolve().parents[2] / 'robot_description/worlds/inspection_cell.sdf'
    world = ET.parse(sdf).getroot().find('world')
    route = world.find("model[@name='route_markings']")
    shorten_first_station_curve(route, factor=.9)
    obstacles = []
    for name in ('station_1', 'station_2', 'conveyor_crossing'):
        model = world.find(f"model[@name='{name}']")
        origin = list(map(float, (model.findtext('pose') or '0 0 0 0 0 0').split()))
        for collision in model.findall('./link/collision'):
            pose = list(map(float, (collision.findtext('pose') or '0 0 0 0 0 0').split()))
            box = collision.findtext('geometry/box/size')
            radius = collision.findtext('geometry/cylinder/radius')
            if box:
                sx, sy, _ = map(float, box.split())
                obstacles.append((origin[0]+pose[0], origin[1]+pose[1], pose[5], sx/2, sy/2, None))
            elif radius:
                obstacles.append((origin[0]+pose[0], origin[1]+pose[1], 0, 0, 0, float(radius)))
    relevant = {'route_celda_1_to_curva_salida', 'route_salida_celda_1_to_borde_izquierdo',
                'route_borde_izquierdo_to_diagonal_superior'}
    for visual in route.findall('./link/visual'):
        name = visual.get('name', '')
        if name not in relevant and not name.startswith('route_curva_salida_celda_1_'):
            continue
        pose = list(map(float, visual.findtext('pose').split()))
        length = float(visual.findtext('geometry/box/size').split()[0])
        for i in range(51):
            t = i/50 - .5
            px = pose[0] + t*length*math.cos(pose[5])
            py = pose[1] + t*length*math.sin(pose[5])
            for ox, oy, angle, hx, hy, radius in obstacles:
                x, y = px-ox, py-oy
                if radius is not None:
                    distance = max(0.0, math.hypot(x, y)-radius)
                else:
                    local_x = math.cos(angle)*x + math.sin(angle)*y
                    local_y = -math.sin(angle)*x + math.cos(angle)*y
                    distance = math.hypot(max(abs(local_x)-hx, 0), max(abs(local_y)-hy, 0))
                assert distance >= .125, f'{name} queda a {distance:.3f} m de un obstáculo'


def test_route_progress_follows_order_and_stops_with_real_robot():
    route = RouteProgress([[0, 0, .1, 0], [.1, 0, .1, .1]])
    assert route.update(10, 10, 0)[:2] == (0, 0)
    x, y, _ = route.update(10.1, 10, .05)
    assert abs(x - .1) < 1e-8 and abs(y) < 1e-8
    x, y, heading = route.update(10.2, 10, .05)
    assert abs(x - .1) < 1e-8 and abs(y - .1) < 1e-8
    assert abs(heading - math.pi/2) < 1e-8
    assert route.update(10.2, 10, 0)[:2] == (x, y)
    assert route.update(12, 10, 1)[:2] == (x, y)  # odometry jump


def test_route_gain_and_station_anchor():
    route = RouteProgress([[0, 0, 1, 0], [1, 0, 1, 1]])
    route.update(0, 0, 0)
    x, y, _ = route.update(.1, 0, .05, gain=1.2)
    assert abs(x-.12) < 1e-8 and abs(y) < 1e-8
    route.progress = route.nearest_progress(1, .5)
    assert abs(route.progress-1.5) < 1e-8
    x, y, _ = route.update(.1, 0, 0)
    assert abs(x-1) < 1e-8 and abs(y-.5) < 1e-8


def test_route_correction_is_bounded_and_respects_direction():
    route = [[0.0, 0.0, 1.0, 0.0]]
    x, y, used = project_near_route(.5, .1, 0, route)
    assert used and x == .5 and 0 < y < .1
    assert not project_near_route(.5, .3, 0, route)[2]
    assert not project_near_route(.5, .1, math.pi, route)[2]


def test_pose_is_relative_to_initial_physical_position_and_heading():
    class Client:
        def service_is_ready(self): return True
        def call_async(self, request):
            self.request = request
            return SimpleNamespace(done=lambda: True, result=lambda: SimpleNamespace(success=True))
    class MockTwin:
        odom_origin = None
        last_pose_time = 0.0
        pending = None
        last_diagnostic = 0.0
        client = Client()
        clock = 0
        def get_clock(self):
            self.clock += 1
            return SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=self.clock * 1_000_000_000))
        def get_logger(self): return SimpleNamespace(info=lambda x: None, warning=lambda x: None)
        def get_parameter(self, name):
            return SimpleNamespace(value={'origin_x': .35, 'origin_y': -.1, 'origin_z': .0135, 'origin_yaw': 0.0}[name])
    twin = MockTwin()
    msg = Odometry()
    msg.pose.pose.position.x = 2.68
    msg.pose.pose.position.y = -.51
    msg.pose.pose.orientation.z = math.sin(math.pi/4)
    msg.pose.pose.orientation.w = math.cos(math.pi/4)
    DigitalTwin.odom(twin, msg)
    assert abs(twin.client.request.pose.position.x - .35) < 1e-9
    assert abs(twin.client.request.pose.position.y + .1) < 1e-9
    msg.pose.pose.position.y += 1.0
    DigitalTwin.odom(twin, msg)
    assert abs(twin.client.request.pose.position.x - 1.35) < 1e-9
    assert abs(twin.client.request.pose.position.y + .1) < 1e-9
    # A lateral detour and a physical turn must remain visible in the twin.
    msg.pose.pose.position.x += .25
    msg.pose.pose.orientation.z = math.sin(math.pi/2)
    msg.pose.pose.orientation.w = math.cos(math.pi/2)
    DigitalTwin.odom(twin, msg)
    assert abs(twin.client.request.pose.position.x - 1.35) < 1e-9
    assert abs(twin.client.request.pose.position.y - (-.35)) < 1e-9
    assert abs(twin.client.request.pose.orientation.z - math.sin(math.pi/4)) < 1e-9
    assert abs(twin.client.request.pose.orientation.w - math.cos(math.pi/4)) < 1e-9


def test_shortened_return_is_continuous_and_closes():
    from assemblyscout_physical.twin_scene import shorten_return, route_segments
    sdf = Path(__file__).resolve().parents[2] / 'robot_description/worlds/inspection_cell.sdf'
    route = ET.parse(sdf).getroot().find("world/model[@name='route_markings']")
    shorten_first_station_curve(route, factor=.9)
    shorten_return(route)
    close_return_to_start(route)
    segments = route_segments(route)
    assert math.dist(segments[0][:2], segments[-1][2:]) < 1e-6
    assert max(math.dist(a[2:], b[:2]) for a, b in zip(segments, segments[1:])) < .025


def test_real_proximity_clears_stale_values():
    import json
    from sensor_msgs.msg import Range
    class Publisher:
        def publish(self, msg): self.value = json.loads(msg.data)
    class MockTwin:
        ranges = {}
        sensor_publisher = Publisher()
        def get_logger(self): return SimpleNamespace(info=lambda message: None)
    twin = MockTwin()
    msg = Range(range=.5, min_range=.03, max_range=2.0)
    DigitalTwin.range_reading(twin, 'front', msg)
    DigitalTwin.publish_ranges(twin)
    assert twin.sensor_publisher.value['sensors']['front']['min_distance_m'] == .5
    assert twin.sensor_publisher.value['sensors']['front']['state'] == 'free'
    twin.ranges['front'] = (.5, 0)
    DigitalTwin.publish_ranges(twin)
    assert not twin.sensor_publisher.value['sensors']['front']['has_reading']
