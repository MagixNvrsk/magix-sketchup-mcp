# test/test_loft.rb
#
# Pure geometry tests for loft_profiles (handlers/loft.rb). No SketchUp is
# needed: rings are plain [x, y, z] mm arrays, and the closed-volume sanity
# helper triangulates the same rings the handler hands to PolygonMesh.
require "minitest/autorun"

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/loft"

class TestLoft < Minitest::Test
  L = MCPforSketchUp::Handlers::Loft
  SE = MCPforSketchUp::Core::StructuredError

  def opts(overrides = {})
    { segments: 32, morphing: nil, power_start: 2.0, power_end: 6.0,
      twist_deg: 0.0, twist_distribution: "linear", caps: [true, true] }.merge(overrides)
  end

  def circle_points(radius, z, count = 48)
    Array.new(count) do |i|
      angle = 2.0 * Math::PI * i / count
      [radius * Math.cos(angle), radius * Math.sin(angle), z]
    end
  end

  # Rectangle starting at the +X side midpoint, like circle_points at angle 0;
  # the two extra edge midpoints exercise collinear-corner simplification.
  def rect_points(w, h, z)
    [[w / 2.0, 0.0, z], [w / 2.0, h / 2.0, z], [-w / 2.0, h / 2.0, z],
     [-w / 2.0, 0.0, z], [-w / 2.0, -h / 2.0, z], [w / 2.0, -h / 2.0, z]]
  end

  def superellipse_profile(a, b, z, power = 4.0)
    L.superellipse_ring([0.0, 0.0, z], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                        a, b, power, 48)
  end

  def assert_refused(pattern)
    err = assert_raises(SE) { yield }
    assert_equal(-32602, err.code)
    assert_match(pattern, err.message)
  end

  # Signed tetrahedron sum over the same side quads and fan caps the handler
  # builds; absolute value is the closed solid volume in mm^3.
  def pure_volume(rings, segments)
    vertices = rings.flatten(1)
    center = vertices.reduce([0.0, 0.0, 0.0]) do |sum, p|
      [sum[0] + p[0], sum[1] + p[1], sum[2] + p[2]]
    end.map { |v| v / vertices.length.to_f }
    triangles = []
    (0...(rings.length - 1)).each do |i|
      lower = rings[i]
      upper = rings[i + 1]
      segments.times do |k|
        k2 = (k + 1) % segments
        triangles << [lower[k], lower[k2], upper[k2]]
        triangles << [lower[k], upper[k2], upper[k]]
      end
    end
    first = rings.first
    last = rings.last
    (1...(segments - 1)).each do |k|
      triangles << [first[0], first[k + 1], first[k]]
      triangles << [last[0], last[k], last[k + 1]]
    end
    volume = triangles.sum do |a, b, c|
      ab = L.sub(a, center)
      bb = L.sub(b, center)
      cb = L.sub(c, center)
      L.dot(ab, L.cross(bb, cb))
    end / 6.0
    volume.abs
  end

  def ring_angle_deg(point)
    Math.atan2(point[1], point[0]) * 180.0 / Math::PI
  end

  # 3.1 circle R50 <-> rectangle 200x100, superellipse
  def test_superellipse_circle_to_rectangle_is_closed_positive_volume
    plan = L.build_rings([circle_points(50, 0), rect_points(200, 100, 200)], opts)
    assert_equal "superellipse", plan[:morphing]
    assert_equal 2, plan[:rings].length
    assert_equal 32 * (plan[:rings].length - 1) + 2, 34
    assert_operator pure_volume(plan[:rings], 32), :>, 0.0
    assert_equal 0.0, plan[:twist_deg_applied]
    assert_equal 0, plan[:phase_shift_total]
    assert_equal 0.0, plan[:axis_mm][0][2]
    assert_equal 200.0, plan[:axis_mm][1][2]
  end

  # 3.2 twist_deg=90 over 200 mm height: last ring 90°, middle ring 45°
  def test_twist_rotates_last_ring_90_and_middle_ring_45
    profiles = [circle_points(40, 0), circle_points(40, 100), circle_points(40, 200)]
    plan = L.build_rings(profiles, opts(morphing: "linear", twist_deg: 90.0))
    first = plan[:rings][0][0]
    middle = plan[:rings][1][0]
    last = plan[:rings][2][0]
    assert_in_delta 0.0, ring_angle_deg(first), 0.1
    assert_in_delta 45.0, ring_angle_deg(middle), 0.1
    assert_in_delta 90.0, ring_angle_deg(last), 0.1
    assert_in_delta 40.0, Math.hypot(middle[0], middle[1]), 1e-6
    assert_in_delta 200.0, last[2], 1e-9
  end

  # 3.3 ease vs linear give different intermediate angles; ease < linear here (t=0.25)
  def test_ease_and_linear_twist_distributions_differ
    profiles = [circle_points(40, 0), circle_points(40, 50), circle_points(40, 200)]
    linear = L.build_rings(profiles, opts(morphing: "linear", twist_deg: 90.0,
                                          twist_distribution: "linear"))
    ease = L.build_rings(profiles, opts(morphing: "linear", twist_deg: 90.0,
                                        twist_distribution: "ease"))
    linear_angle = ring_angle_deg(linear[:rings][1][0])
    ease_angle = ring_angle_deg(ease[:rings][1][0])
    assert_in_delta 0.25, linear[:levels][1], 1e-9
    assert_in_delta 22.5, linear_angle, 0.1
    assert_in_delta 14.0625, ease_angle, 0.1
    assert_operator ease_angle, :<, linear_angle
  end

  # 3.4 five sections, linear: 4 bands, faces = segments*4 + 2, phase shifts sum 0
  def test_five_section_linear_loft
    profiles = [
      circle_points(100, 0),
      superellipse_profile(100, 75, 50, 4.0),
      rect_points(200, 100, 100),
      superellipse_profile(80, 60, 150, 4.0),
      circle_points(60, 200)
    ]
    plan = L.build_rings(profiles, opts(morphing: "linear"))
    assert_equal "linear", plan[:morphing]
    assert_equal 5, plan[:rings].length
    assert_equal 32 * (5 - 1) + 2, 130
    assert_operator pure_volume(plan[:rings], 32), :>, 0.0
    assert_equal [0.0, 0.25, 0.5, 0.75, 1.0], plan[:levels].map { |v| v.round(6) }
    assert_equal 0, plan[:phase_shift_total]
  end

  # 3.5 arbitrary input order is sorted by centroid projection on the loft axis
  def test_profiles_are_sorted_by_axis_projection
    profiles = [
      circle_points(80, 200),
      circle_points(40, 0),
      circle_points(60, 100)
    ]
    plan = L.build_rings(profiles, opts(morphing: "linear"))
    centroids = plan[:rings].map { |ring| L.centroid(ring) }
    assert_equal [0.0, 100.0, 200.0], centroids.map { |c| c[2].round(6) }
    assert_equal [0.0, 0.5, 1.0], plan[:levels].map { |v| v.round(6) }
    radii = plan[:rings].map do |ring|
      ring.map { |p| Math.hypot(p[0] - centroids[0][0], p[1] - centroids[0][1]) }.max
    end
    assert_in_delta 40.0, radii[0], 1e-6
    assert_in_delta 60.0, radii[1], 1e-6
    assert_in_delta 80.0, radii[2], 1e-6
  end

  # 3.6 refusal cases
  def test_superellipse_with_triangle_is_refused
    triangle = [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [50.0, 80.0, 0.0]]
    assert_refused(/morphing=linear/) do
      L.build_rings([triangle, rect_points(100, 100, 200)], opts(morphing: "superellipse"))
    end
  end

  def test_superellipse_with_three_profiles_is_refused
    profiles = [circle_points(40, 0), rect_points(100, 100, 100), circle_points(40, 200)]
    assert_refused(/exactly 2 profiles/) do
      L.build_rings(profiles, opts(morphing: "superellipse"))
    end
  end

  def test_open_edge_loop_is_refused
    open_segments = [
      [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0]],
      [[100.0, 0.0, 0.0], [100.0, 100.0, 0.0]],
      [[100.0, 100.0, 0.0], [0.0, 100.0, 0.0]]
    ]
    assert_refused(/closed loop/) { L.closed_loop_from_segments(open_segments, "profile 0") }
  end

  def test_twist_over_300_degrees_is_refused
    params = {
      "profiles" => [
        { "points" => circle_points(40, 0) },
        { "points" => circle_points(40, 100) }
      ],
      "twist_deg" => 350
    }
    assert_refused(/twist_deg/) { L.parse_params(params) }
  end

  def test_more_than_16_profiles_is_refused
    profiles = Array.new(17) { |i| { "points" => circle_points(20, i * 10) } }
    assert_refused(/2\.\.16/) { L.parse_params("profiles" => profiles) }
  end

  def test_segments_are_clamped_and_defaults_apply
    base = { "profiles" => [
      { "points" => circle_points(40, 0) },
      { "points" => circle_points(40, 100) }
    ] }
    assert_equal 32, L.parse_params(base)[:segments]
    assert_equal 8, L.parse_params(base.merge("segments" => 1))[:segments]
    assert_equal 256, L.parse_params(base.merge("segments" => 999))[:segments]
    assert_equal [true, true], L.parse_params(base)[:caps]
    assert_equal "linear", L.parse_params(base)[:twist_distribution]
  end

  # 3.7 superellipse + twist 45°: closed solid with positive volume, between
  # the linear morph variants (same profiles, twisted in the opposite sense).
  def test_superellipse_with_twist_is_closed_and_sane
    profiles = [circle_points(50, 0), rect_points(200, 100, 200)]
    super_plan = L.build_rings(profiles, opts(morphing: "superellipse", twist_deg: 45.0))
    plain_plan = L.build_rings(profiles, opts(morphing: "superellipse", twist_deg: 0.0))
    linear_pos = L.build_rings(profiles, opts(morphing: "linear", twist_deg: 45.0))
    linear_neg = L.build_rings(profiles, opts(morphing: "linear", twist_deg: -45.0))
    super_volume = pure_volume(super_plan[:rings], 32)
    low = [pure_volume(linear_pos[:rings], 32), pure_volume(linear_neg[:rings], 32)].min
    high = [pure_volume(linear_pos[:rings], 32), pure_volume(linear_neg[:rings], 32)].max
    assert_operator super_volume, :>, 0.0
    delta = ring_angle_deg(super_plan[:rings][1][0]) - ring_angle_deg(plain_plan[:rings][1][0])
    delta = ((delta + 180.0) % 360.0) - 180.0
    assert_in_delta 45.0, delta, 0.1
    assert_operator super_volume, :>=, low * 0.95
    assert_operator super_volume, :<=, high * 1.05
  end

  def test_self_intersection_risk_flag
    profiles = [circle_points(50, 0), rect_points(200, 100, 200)]
    risky = L.build_rings(profiles, opts(morphing: "superellipse", twist_deg: 100.0, segments: 32))
    safe = L.build_rings(profiles, opts(morphing: "superellipse", twist_deg: 100.0, segments: 48))
    assert risky[:self_intersection_risk]
    refute safe[:self_intersection_risk]
  end

  # 3.1/3.4 logical face contract and planar-quad detection used by build_group.
  def test_logical_face_count_and_planar_quad_detection
    two = L.build_rings([circle_points(50, 0), rect_points(200, 100, 200)], opts)
    five = L.build_rings(
      [circle_points(100, 0), superellipse_profile(100, 75, 50, 4.0),
       rect_points(200, 100, 100), superellipse_profile(80, 60, 150, 4.0),
       circle_points(60, 200)],
      opts(morphing: "linear")
    )
    assert_equal 34, L.logical_face_count(two, opts)
    assert_equal 130, L.logical_face_count(five, opts)
    assert_equal 33, L.logical_face_count(two, opts(caps: [true, false]))
    assert_equal 32, L.logical_face_count(two, opts(caps: [false, false]))

    flat = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]
    warped = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.2], [0.0, 1.0, 0.0]]
    assert L.planar_quad?(flat)
    refute L.planar_quad?(warped)
  end
end
