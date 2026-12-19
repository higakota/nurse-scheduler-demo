import copy,json,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
from test_scheduler import sample
from scheduler_engine import prepare,generate,verify,finish_policy
from meeting_rules import check_meeting_overlap,noon_absent,noon_input_warnings
from staff_preferences import senior_missing,total_senior_missing,roster_notices,improve_senior
from schedule_display import monthly_display
from staff_schema import SCHEMA,ensure_staff_schema

class SeniorNoonTest(unittest.TestCase):
    def noon(self, participants=("1",)):
        return dict(id="lunch",date="2026-02-02",title="昼の打合せ",participants=list(participants),period="noon",start="12:15",end="13:00")

    def test_noon_does_not_change_shift_options_or_required_counts(self):
        data=sample()
        before=prepare(data)
        data["monthly_settings"]["meetings"]=[self.noon()]
        after=prepare(data)
        self.assertEqual(after["errors"],[])
        self.assertEqual(after["options"],before["options"])
        self.assertEqual(after["requirements"],before["requirements"])

    def test_legacy_pm_meeting_still_removes_pm_clinical_assignment(self):
        data=sample()
        meeting=self.noon();meeting.pop("period");meeting["start"]=meeting["end"]=""
        data["monthly_settings"]["meetings"]=[meeting]
        self.assertTrue(all(pair[1]=="M" for pair in prepare(data)["options"][1][0]))

    def test_noon_can_coexist_with_pm_meeting_without_times(self):
        lunch=self.noon();lunch.update(start="",end="")
        afternoon=dict(lunch,id="pm",period="pm")
        check_meeting_overlap([lunch],afternoon)
        with self.assertRaises(ValueError):
            check_meeting_overlap([afternoon],dict(afternoon,id="second"))

    def test_all_day_rest_is_not_counted_as_lunch_attendance(self):
        data=sample()
        data["monthly_settings"]["meetings"]=[self.noon()]
        data["monthly_settings"]["wishes"]["1_2026-02-02"]="full"
        data["monthly_settings"]["targets"]["1"]="28"
        result=generate(data,seconds=2)
        self.assertEqual(result["status"],"success",result["messages"])
        self.assertEqual(result["grid"][1][0],"RR")
        display=monthly_display(result["problem"]["days"],result["problem"]["people"],result["grid"],data["monthly_settings"],doctor_plans=data["doctor_plans"])
        self.assertEqual(display["rows"][0]["cells"][1]["noon_titles"],[])
        self.assertTrue(any("出席しません" in note for note in display["notices"]))

    def test_lunch_badge_does_not_replace_work_code(self):
        data=sample();data["monthly_settings"]["meetings"]=[self.noon()]
        result=generate(data,seconds=2)
        self.assertEqual(result["status"],"success")
        self.assertNotIn("M",result["grid"][1][0])
        display=monthly_display(result["problem"]["days"],result["problem"]["people"],result["grid"],data["monthly_settings"],doctor_plans=data["doctor_plans"])
        self.assertEqual(display["rows"][0]["cells"][1]["noon_titles"],["昼の打合せ"])

    def test_split_paid_and_requested_rest_excludes_noon(self):
        monthly=dict(wishes={"1_2026-02-02":"am"},meetings=[self.noon()])
        leaves={"1_2026-02-02":"pm"}
        self.assertTrue(noon_absent(monthly,leaves,"1","2026-02-02"))
        self.assertEqual(len(noon_input_warnings(monthly,leaves,{"1":"仮名看護"})),1)
        self.assertFalse(noon_absent(monthly,{},"1","2026-02-02"))

    def test_senior_unavailable_is_warning_not_infeasible(self):
        data=sample()
        data["staff"][0]["senior"]=1
        data["monthly_settings"]["targets"]["1"]="28"
        data["monthly_settings"]["wishes"]["1_2026-02-02"]="full"
        result=generate(data,seconds=2)
        self.assertEqual(result["status"],"success",result["messages"])
        self.assertEqual(verify(result["problem"],result["grid"]),[])
        self.assertEqual(total_senior_missing(result["problem"],result["grid"]),2)
        self.assertTrue(any("大ベテラン" in message for message in result["messages"]))

    def test_no_senior_setting_does_not_add_warnings(self):
        data=sample();result=generate(data,seconds=2)
        self.assertFalse(any("大ベテラン" in message for message in result["messages"]))

    def test_seniors_are_spread_when_work_days_allow_it(self):
        data=sample(open_days=(2,3),regular_count=5)
        for person in data["staff"][:2]:
            person["senior"]=1
            data["monthly_settings"]["targets"][str(person["id"])]="27"
        result=generate(data,seconds=3)
        self.assertEqual(result["status"],"success",result["messages"])
        self.assertEqual(total_senior_missing(result["problem"],result["grid"]),0)
        self.assertEqual(verify(result["problem"],result["grid"]),[])

    def test_half_day_group_coverage_is_evaluated_separately(self):
        data=sample();data["staff"][0]["senior"]=1
        problem=prepare(data)
        rows=("DR","DD","DD","DD","CC")
        self.assertEqual(senior_missing(problem,1,rows),1)

    def test_existing_database_upgrade_preserves_staff(self):
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(Path(folder)/"old.sqlite3")) as db:
            db.row_factory=sqlite3.Row
            old=SCHEMA.replace("    senior INTEGER NOT NULL DEFAULT 0 CHECK(senior IN (0,1)),\n","")
            db.execute("CREATE TABLE staff "+old)
            db.execute("INSERT INTO staff(id,name,role,employment,veteran) VALUES(7,'仮名看護','nurse','full',1)")
            db.commit()
            ensure_staff_schema(db)
            ensure_staff_schema(db)
            row=dict(db.execute("SELECT * FROM staff").fetchone())
            self.assertEqual((row["id"],row["name"],row["veteran"],row["senior"]),(7,"仮名看護",1,0))

    def test_older_backup_gains_senior_default_without_losing_rows(self):
        from data_backup import validated_backup
        with closing(sqlite3.connect(":memory:")) as db:
            old=SCHEMA.replace("    senior INTEGER NOT NULL DEFAULT 0 CHECK(senior IN (0,1)),\n","")
            db.execute("CREATE TABLE staff "+old)
            db.execute("INSERT INTO staff(id,name,role,employment,veteran) VALUES(42,'仮名看護','nurse','full',1)")
            clean,counts=validated_backup(db.serialize())
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(clean)
            self.assertEqual(db.execute("SELECT id,senior FROM staff").fetchone(),(42,0))


class SeniorNoonRouteTest(unittest.TestCase):
    def setUp(self):
        from test_monthly import MonthlyTest
        self.fixture=MonthlyTest("test_save_reload_month_isolation")
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def test_meeting_kind_is_saved_and_can_coexist_with_afternoon(self):
        f=self.fixture
        response=f.post(action="meeting_add",meeting_date="2026-10-05",title="昼の打合せ",participants=["1"],period="noon")
        self.assertEqual(response.status_code,302)
        self.assertEqual(f.stored()["meetings"][0]["period"],"noon")
        response=f.post(action="meeting_add",meeting_date="2026-10-05",title="午後の打合せ",participants=["1"])
        self.assertEqual(response.status_code,302)
        page=f.client.get("/monthly?month=2026-10").get_data(as_text=True)
        self.assertIn("昼：昼の打合せ",page)
        self.assertIn("お昼の会",page)

    def test_noon_full_rest_warning_keeps_original_request(self):
        f=self.fixture
        f.post(action="settings",target_1="9",**{"wish_1_2026-10-05":"full"})
        f.post(action="meeting_add",meeting_date="2026-10-05",title="昼の打合せ",participants=["1"],period="noon")
        page=f.client.get("/monthly?month=2026-10").get_data(as_text=True)
        self.assertIn("全日休み・終日不在のため出席しません",page)
        self.assertEqual(f.stored()["wishes"]["1_2026-10-05"],"full")

    def test_staff_senior_setting_is_persisted_and_is_also_veteran(self):
        from app import connect_db
        f=self.fixture
        f.client.get("/staff")
        response=f.client.post("/staff",data=dict(csrf_token=f.token,id="1",name="仮名看護",role="nurse",employment="full",senior="1"))
        self.assertEqual(response.status_code,302)
        with closing(connect_db()) as db:
            row=db.execute("SELECT senior,veteran FROM staff WHERE id=1").fetchone()
            self.assertEqual(tuple(row),(1,1))

    def test_technician_cannot_be_senior_nurse(self):
        from app import connect_db
        f=self.fixture
        f.client.get("/staff")
        f.client.post("/staff",data=dict(csrf_token=f.token,id="1",name="仮名検査",role="technician",employment="part",senior="1"))
        with closing(connect_db()) as db:
            self.assertEqual(tuple(db.execute("SELECT senior,veteran FROM staff WHERE id=1").fetchone()),(0,0))


if __name__=="__main__":
    unittest.main()
