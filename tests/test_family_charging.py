"""Validate family intentions without Home Assistant or real charger access."""
from datetime import datetime, timedelta, timezone
import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest
from zoneinfo import ZoneInfo

pkg = ModuleType('family_charging_test')
pkg.__path__ = [str(Path(__file__).parents[1] / 'custom_components/unplugged_forecast')]
sys.modules[pkg.__name__] = pkg
charging = importlib.import_module(pkg.__name__ + '.charging')
planning = importlib.import_module(pkg.__name__ + '.planning')
UTC = timezone.utc
TZ = ZoneInfo('Australia/Sydney')

class FamilyChargingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026,12,15,1,tzinfo=UTC)
        self.ev = {'id':'car','capacity_kwh':60,'min_soc':20,'max_soc':90,'start_hour':18,'charge_power_kw':7}
        self.local = lambda at: at.astimezone(TZ)

    def test_atomic_edits_preserve_original_on_validation_failure(self):
        old = {'mode':'Tonight','plan':{'status':'Scheduled','ready_by':'old'}}
        with self.assertRaises(ValueError):
            charging.prepare_request(old, {'minimum_soc':70,'finish_by':self.now.isoformat()}, self.ev,self.now,self.local)
        self.assertEqual(old['plan']['ready_by'],'old')
        self.assertNotIn('minimum_soc',old)

    def test_request_validation_and_deadline_order(self):
        for changes in ({'minimum_soc':float('nan')},{'minimum_soc':101},{'arbitrary_service':'turn_on'}, {'control_mode':'unsafe'}, {'finish_by':'2026-12-17T00:00:00'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                charging.prepare_request({},changes,self.ev,self.now,self.local)
        with self.assertRaises(ValueError):
            charging.prepare_request({}, {'mode':'Tomorrow night','finish_by':(self.now+timedelta(hours=3)).isoformat()},self.ev,self.now,self.local)

    def test_minimum_and_vehicle_ceiling_are_independent_forecasts(self):
        settings = {'mode':'Tonight','minimum_soc':60}
        plan = {'start':(self.now+timedelta(hours=7)).isoformat(),'ready_by':(self.now+timedelta(hours=20)).isoformat()}
        data = charging.charging_forecasts(self.now,48,plan,settings,self.ev,85,30)
        self.assertEqual([p['value'] for p in data['required_soc']],[20,20,60,60])
        self.assertEqual([p['value'] for p in data['charging_window']],[0,7,7,7])
        self.assertTrue(all(p['value']==85 for p in data['maximum_soc']))
        self.assertEqual(len(data['maximum_soc']),4)
        settings['control_mode']='Paused'
        self.assertTrue(all(p['value']==0 for p in charging.charging_forecasts(self.now,48,plan,settings,self.ev,85)['charging_window']))

    def test_off_does_not_create_energy_demand(self):
        data = charging.charging_forecasts(self.now,48,{}, {},self.ev,80)
        self.assertTrue(all(p['value']==0 for p in data['required_soc']+data['charging_window']))

    def test_exact_deadline_survives_active_session_and_auto_completion(self):
        deadline=self.now+timedelta(hours=20)
        settings=charging.prepare_request({}, {'mode':'Auto','minimum_soc':60,'finish_by':deadline.isoformat()},self.ev,self.now,self.local)
        plan=planning.update_plan(settings,self.ev,self.now,40,60,True,3,[],self.local)
        self.assertEqual(plan['ready_by'],deadline.isoformat())
        completed=planning.update_plan(settings,self.ev,self.now+timedelta(hours=1),60,60,False,0,[],self.local)
        self.assertEqual(completed['status'],'Completed')
        reopened=planning.update_plan(settings,self.ev,self.now+timedelta(hours=2),55,60,False,0,[],self.local)
        self.assertNotEqual(reopened['status'],'Completed')
        self.assertEqual(reopened['ready_by'],deadline.isoformat())

    def test_completed_exact_auto_deadline_expires_before_the_next_plan(self):
        deadline=self.now+timedelta(hours=20)
        settings={"mode":"Auto","minimum_soc":60,"finish_by":deadline.isoformat(),"plan":{"start":self.now.isoformat(),"ready_by":deadline.isoformat(),"status":"Completed"}}
        now=deadline+timedelta(hours=1)
        plan=planning.update_plan(settings,self.ev,now,60,60,False,0,[],self.local)
        self.assertNotIn("finish_by",settings)
        self.assertGreater(datetime.fromisoformat(plan["ready_by"]),now)
