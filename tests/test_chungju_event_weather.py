import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('event_weather', Path(__file__).resolve().parents[1] / 'tools/refresh_chungju_event_weather.py')
weather = importlib.util.module_from_spec(spec)
spec.loader.exec_module(weather)


class EventForecastTest(unittest.TestCase):
    def fixture(self):
        daily = {'daily': {'time': ['2027-01-09', '2027-01-10']}}
        for field in weather.FIELDS:
            daily['daily'][field + '_gfs_seamless'] = [0, 0]
        return daily

    def test_partial_last_day_is_not_reported_as_dry_or_calm(self):
        data = self.fixture()
        data['daily']['temperature_2m_max_gfs_seamless'][1] = None
        rows = weather.daily_rows(data, weather.EVENTS[0]['dates'])
        self.assertEqual(len(rows[0]['models']), 1)
        self.assertEqual(rows[1]['models'], [])
        self.assertEqual(weather.build_event(weather.EVENTS[0], data, {})['stage'], 'partial')

    def test_weekly_forecast_cannot_leak_outside_its_week(self):
        data = {'weekly': {'time': ['2027-01-04']}}
        for field in ['temperature_2m_mean', 'temperature_2m_anomaly', 'precipitation_mean', 'precipitation_anomaly']:
            data['weekly'][field] = [1]
        self.assertIsNotNone(weather.week_for(data, '2027-01-10'))
        self.assertIsNone(weather.week_for(data, '2027-01-11'))
        self.assertEqual(weather.build_event(weather.EVENTS[0], {}, data)['stage'], 'weekly')

    def test_changes_keep_model_and_date_and_missing_values(self):
        event = weather.build_event(weather.EVENTS[0], self.fixture(), {})
        old = {'events': [copy.deepcopy(event)]}
        event['daily'][0]['models'][0]['wind_gusts_10m_max'] = 9.5
        messages = weather.change_messages(old, [event])
        self.assertEqual(len(messages), 1)
        self.assertIn('2027-01-09 미국 GFS 최대 돌풍: 0m/s → 9.5m/s', messages[0])
        self.assertEqual(weather.change_messages(old, old['events']), [])


if __name__ == '__main__':
    unittest.main()
