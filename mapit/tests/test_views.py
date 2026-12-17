import json
import unittest

from django.test import TestCase, override_settings
from django.conf import settings
from django.contrib.gis.geos import Polygon, Point

from mapit.models import CodeType, NameType, Type, Area, Geometry, Generation, Postcode
from mapit.tests.utils import get_content


class AreaViewsTest(TestCase):
    def setUp(self):
        self.old_generation = Generation.objects.create(
            active=True,
            description="Test old generation",
            )
        self.generation = Generation.objects.create(
            active=True,
            description="Test generation",
            )

        self.big_type = Type.objects.create(
            code="BIG",
            description="A large test area",
            )

        self.small_type = Type.objects.create(
            code="SML",
            description="A small test area",
            )

        self.big_area = Area.objects.create(
            name="Big Area",
            type=self.big_type,
            generation_low=self.generation,
            generation_high=self.generation,
            )

        polygon = Polygon(((-5, 50), (-5, 55), (1, 55), (1, 50), (-5, 50)), srid=4326)
        polygon.transform(settings.MAPIT_AREA_SRID)
        self.big_shape = Geometry.objects.create(
            area=self.big_area, polygon=polygon)

        self.small_area_1 = Area.objects.create(
            name="Small Area 1",
            type=self.small_type,
            generation_low=self.old_generation,
            generation_high=self.generation,
            )

        self.small_area_2 = Area.objects.create(
            name="Small Area 2",
            type=self.small_type,
            generation_low=self.generation,
            generation_high=self.generation,
            )

        self.small_area_3 = Area.objects.create(
            name="Small Area 3",
            type=self.small_type,
            generation_low=self.old_generation,
            generation_high=self.old_generation,
            )

        polygon = Polygon(((-4, 51), (-4, 52), (-3, 52), (-3, 51), (-4, 51)), srid=4326)
        polygon.transform(settings.MAPIT_AREA_SRID)
        self.small_shape_1 = Geometry.objects.create(
            area=self.small_area_1, polygon=polygon)
        self.small_shape_3 = Geometry.objects.create(
            area=self.small_area_3, polygon=polygon)

        polygon = Polygon(((-3, 51), (-3, 52), (-2, 52), (-2, 51), (-3, 51)), srid=4326)
        polygon.transform(settings.MAPIT_AREA_SRID)
        self.small_shape_2 = Geometry.objects.create(
            area=self.small_area_2, polygon=polygon)
        polygon = Polygon(((-2, 53), (-2, 54), (-1, 54), (-1, 53), (-2, 53)), srid=4326)
        polygon.transform(settings.MAPIT_AREA_SRID)
        self.small_shape_3 = Geometry.objects.create(
            area=self.small_area_2, polygon=polygon)

        self.postcode = Postcode.objects.create(
            postcode='PO141NT', location=Point(-3.5, 51.5))

    def test_areas_by_latlon(self):
        response = self.client.get('/point/latlon/51.5,-3.5.json')
        self.assertRedirects(response, '/point/4326/-3.5,51.5.json')

    def test_areas_by_point(self):
        url = '/point/4326/-3.4,51.5.json'
        response = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')

        content = get_content(response)

        self.assertEqual(
            set((int(x) for x in content.keys())),
            set((x.id for x in (self.big_area, self.small_area_1)))
            )

    def test_subdivided_areas_by_point(self):
        # Choose a point that is directly on the boundary of a subdivision, and ensure that
        # looking up the areas for that point returns the correct area.
        (x, y) = self.big_shape.subdivided.first().division.coords[0][1]
        url = f'/point/{settings.MAPIT_AREA_SRID}/{x},{y}.json'
        response = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')

        content = get_content(response)

        self.assertEqual(
            int(list(content.keys())[0]),
            self.big_area.id
        )

    @override_settings(MAPIT_WITHIN_MAXIMUM=1000)
    def test_areas_by_point_within(self):
        url = '/point/4326/-4.001,51.json?within=Bad'
        response = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')
        content = get_content(response)
        self.assertEqual(content, {'code': 400, 'error': 'Bad "within" parameter specified'})

        # (51,-4.001) is about 70m from (51,-4)
        url = '/point/4326/-4.001,51.json'
        response = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')
        content = get_content(response)
        self.assertEqual(
            set((int(x) for x in content.keys())),
            set([self.big_area.id])
            )

        # Want this to pass whatever the SRID is set to
        pt1 = Point(-4.001, 51, srid=4326).transform(settings.MAPIT_AREA_SRID, clone=True)
        pt2 = Point(-4, 51, srid=4326).transform(settings.MAPIT_AREA_SRID, clone=True)
        dist = pt1.distance(pt2)
        url = '/point/4326/-4.001,51.json?within=%f' % (dist * 2)
        response = self.client.get(url, HTTP_ACCEPT_ENCODING='gzip')
        content = get_content(response)
        self.assertEqual(
            set((int(x) for x in content.keys())),
            set((x.id for x in (self.big_area, self.small_area_1)))
            )

    def test_front_page(self):
        response = self.client.get('/')
        self.assertContains(response, 'MapIt')

    @unittest.skipUnless(settings.MAPIT_COUNTRY == 'GB', 'UK only test')
    def test_postcode_submission(self):
        response = self.client.post('/postcode/', {'pc': 'PO14 1NT'}, follow=True)
        self.assertRedirects(response, '/postcode/PO141NT.html')
        response = self.client.post('/postcode/', {'pc': 'PO141NT.'}, follow=True)
        self.assertRedirects(response, '/postcode/PO141NT.html')

    def test_postcode_endpoint(self):
        response = self.client.get('/postcode/PO141NT')
        content = get_content(response)
        self.assertNotIn(self.small_area_3.id, content['areas'])
        response = self.client.get('/postcode/PO141NT?min_generation=1')
        content = get_content(response)
        self.assertIn(str(self.small_area_3.id), content['areas'])

    def test_json_links(self):
        id = self.big_area.id
        url = '/area/%d/covers.html?type=SML' % id
        response = self.client.get(url)
        self.assertContains(response, '/area/%d/covers?type=SML' % id)

    def test_example_postcode(self):
        id = self.small_area_1.id
        url = '/area/%d/example_postcode' % id
        response = self.client.get(url)
        content = get_content(response)
        self.assertEqual(content, str(self.postcode))

    def test_nearest_with_bad_srid(self):
        url = '/nearest/84/0,0.json'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)
        content = json.loads(response.content.decode('utf-8'))
        self.assertEqual(content, {
            'code': 400, 'error': 'Point outside the area geometry'
        })

    def test_nearest(self):
        url = '/nearest/4326/4,52.json'
        response = self.client.get(url)
        content = get_content(response)
        self.assertEqual(content, {'postcode': {
            'coordsyst': 'G',
            'distance': 519051.0,
            'easting': 295977,
            'northing': 178963,
            'postcode': 'PO14 1NT',
            'wgs84_lat': 51.5, 'wgs84_lon': -3.5
        }})

    def test_areas_polygon_valid(self):
        id1 = self.small_area_1.id
        id2 = self.small_area_2.id
        url = '/areas/%d,%d.geojson' % (id1, id2)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = json.loads(response.content.decode('utf-8'))
        self.assertEqual(len(content), 2)

    def test_areas_children(self):
        id = self.small_area_1.id
        url = '/area/%d/children' % id
        content = get_content(self.client.get(url))
        self.assertEqual(len(content), 0)

        id = self.small_area_2.id
        url = '/area/%d/children.geojson' % id
        content = get_content(self.client.get(url))
        self.assertIn('error', content)

    def test_areas_by_type(self):
        url = '/areas/SML'
        content = get_content(self.client.get(url))
        self.assertIn(str(self.small_area_1.id), content)
        self.assertIn(str(self.small_area_2.id), content)

        url = '/areas/SML.geojson'
        content = get_content(self.client.get(url))
        self.assertEqual(len(content), 2)

    def test_areas_polygon_one_id(self):
        id = self.small_area_1.id

        url_area = '/area/%d.geojson' % id
        response_area = self.client.get(url_area)
        self.assertEqual(response_area.status_code, 200)
        content_area = json.loads(response_area.content.decode('utf-8'))

        url_area = '/area/%d.kml' % id
        response_area = self.client.get(url_area)
        self.assertEqual(response_area.status_code, 200)
        self.assertContains(response_area, '<kml')

        url_areas = '/areas/%d.geojson' % id
        response_areas = self.client.get(url_areas)
        self.assertEqual(response_areas.status_code, 200)
        content_areas = json.loads(response_areas.content.decode('utf-8'))

        self.assertEqual(content_area, content_areas['features'][0]['geometry'])
        self.assertEqual(content_areas['type'], 'FeatureCollection')

    def test_areas_polygon_geometry(self):
        id = self.small_area_1.id

        url_area = '/area/%d/geometry' % id
        response_area = self.client.get(url_area)
        self.assertEqual(response_area.status_code, 200)
        content_area = get_content(response_area)
        self.assertEqual(round(content_area['centre_lat'], 6), 51.5)
        self.assertEqual(round(content_area['centre_lon'], 6), -3.5)

        url_areas = '/areas/%d/geometry' % id
        response_areas = self.client.get(url_areas)
        self.assertEqual(response_areas.status_code, 200)
        content_areas = get_content(response_areas)
        self.assertEqual(content_area, content_areas[str(id)])

    def test_areas_polygon_bad_params(self):
        url = '/areas/99999.geojson'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

        id = self.small_area_1.id
        url = '/areas/%d.geojson?simplify_tolerance=a' % id
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)


class SimpleViewsTest(TestCase):
    def setUp(self):
        Generation.objects.create(active=True, description="Old generation",)
        Generation.objects.create(active=True, description="Current generation",)
        Type.objects.create(code="BIG", description="A large test area",)
        Type.objects.create(code="SML", description="A small test area",)
        CodeType.objects.create(code="WMC", description="Constituency",)
        CodeType.objects.create(code="CTY", description="County council",)
        NameType.objects.create(code="G", description="Government",)
        NameType.objects.create(code="C", description="Community",)

    def test_generations_endpoint(self):
        response = self.client.get('/generations')
        content = get_content(response)
        content = list(content.items())
        self.assertEqual(len(content), 2)
        self.assertEqual(content[0][1]['active'], True)
        self.assertEqual(content[0][1]['description'], 'Old generation')
        self.assertEqual(content[1][1]['active'], True)
        self.assertEqual(content[1][1]['description'], 'Current generation')
        response = self.client.get('/generations.html')
        self.assertContains(response, 'Old generation')
        self.assertContains(response, 'Current generation')

    def test_types_endpoint(self):
        response = self.client.get('/types')
        content = get_content(response)
        self.assertEqual(content['area'], {'BIG': 'A large test area', 'SML': 'A small test area'})
        self.assertEqual(content['code'], {'CTY': 'County council', 'WMC': 'Constituency'})
        self.assertEqual(content['name'], {'C': 'Community', 'G': 'Government'})
        response = self.client.get('/types.html')
        self.assertContains(response, 'A large test area')
        self.assertContains(response, 'County council')
        self.assertContains(response, 'Community')

    def test_hyphenated_postcode_error_is_json(self):
        response = self.client.get('/postcode/F-54110')
        self.assertEqual(response.status_code, 400)
        content = get_content(response)
        self.assertIn('error', content)
        self.assertIn('F54110', content['error'])
