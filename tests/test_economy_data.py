import unittest
from decimal import Decimal
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from saratov_atlas.economy import kopecks, normalize_projects, parse_budget, district_name

class EconomyDataTests(unittest.TestCase):
    def test_duhovnitsky_aliases_share_one_territory_without_merging_projects(self):
        row = {'A':'1','B':'Ферма','C':'Инвестор','D':'Духовницкий','E':'2021','F':'2028','G':'10','source_row':6}
        rows, _ = normalize_projects([row, row | {'A':'2','B':'Цех','D':'Духовницкий район','source_row':7}], 'snapshot')
        self.assertEqual(len(rows), 2)
        self.assertEqual({tuple(p['territories']) for p in rows}, {('Духовницкий район',)})
        self.assertEqual([p['location_text'] for p in rows], ['Духовницкий', 'Духовницкий район'])
        self.assertEqual(district_name('  Духовницкий  '), 'Духовницкий район')

    def test_budget_amounts_preserve_cents_and_sign(self):
        self.assertEqual(kopecks('187823624606,24'),18782362460624)
        self.assertEqual(kopecks('-61 362 270,00'),-6136227000)
        with self.assertRaises(ValueError):kopecks('1,001')

    def test_missing_plan_is_not_zero_and_dates_are_planned(self):
        base={'A':'1','B':'Проект','C':'Инвестор','D':'МО «Город Саратов», Татищевский','E':'2021','F':'2028','source_row':6}
        rows,report=normalize_projects([base|{'G':'-'},base|{'A':'2','B':'Другой проект','G':'0','source_row':7}],'snapshot')
        self.assertIsNone(rows[0]['planned_jobs']);self.assertEqual(rows[1]['planned_jobs'],0)
        self.assertEqual(rows[0]['territories'],['Город Саратов','Татищевский район'])
        self.assertIsNone(rows[0]['organization_id']);self.assertEqual(rows[0]['status'],'В реестре реализуемых')
        self.assertEqual(report['planned_jobs_missing'],1)

    def test_conflicting_duplicate_cannot_silently_replace_plan(self):
        row={'A':'1','B':'Проект','C':'Инвестор','D':'Турковский','E':'2021','F':'2028','G':'10','source_row':6}
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            normalize_projects([row,row|{'G':'20','source_row':7}],'snapshot')

    def test_different_projects_of_same_investor_remain_separate(self):
        row={'A':'1','B':'Ферма','C':'Инвестор','D':'Турковский','E':'2021','F':'2028','G':'10','source_row':6}
        rows,_=normalize_projects([row,row|{'A':'2','B':'Цех','source_row':7}],'snapshot')
        self.assertEqual(len(rows),2)

    def test_enacted_totals_and_hierarchy_are_independent_controls(self):
        law='доходов в сумме 100,00 рубля, расходов в сумме 120,00 рубля и дефицита в сумме 20,00 рубля'
        expense=[['Образование','07','','120,00'],['Подраздел','07','01','120,00']]
        income=[['Доходы','000 1 00 00000 00 0000 000','100,00'],['Группа','000 1 01 00000 00 0000 000','100,00']]
        result=parse_budget(law,expense,income,'snapshot');self.assertEqual(result['expenditure_kopecks'],12000)
        with self.assertRaisesRegex(ValueError,'subsections'):
            parse_budget(law,[expense[0],expense[1][:-1]+['119,00']],income,'snapshot')
        with self.assertRaisesRegex(ValueError,'Income groups'):
            parse_budget(law,expense,[income[0],income[1][:-1]+['99,00']],'snapshot')

if __name__=='__main__':unittest.main()
