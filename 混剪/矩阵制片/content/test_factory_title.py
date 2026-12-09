import unittest
from factory_title import title_lines, restore_auto_lines

class FactoryTitleTests(unittest.TestCase):
    def test_semantic_boundaries(self):
        self.assertEqual(title_lines('打样前如何确认批次与样本对应关系'), ['打样前如何确认','批次与样本对应关系'])
        self.assertEqual(title_lines('打样前如何明确原料需求'), ['打样前','如何明确原料需求'])
        self.assertEqual(title_lines('发需求单时如何结构化表达'), ['发需求单时','如何结构化表达'])
        self.assertEqual(title_lines('两家工厂比选：如何通过需求单明确差异'), ['两家工厂比选：','如何通过需求单明确差异'])

    def test_preserves_custom_and_complete_text(self):
        request={'title':'发需求单时如何结构化表达','title_lines':['发需求单时','如何结构化表达']}
        self.assertEqual(restore_auto_lines(request),request)
        self.assertEqual(title_lines('批次\n对应关系'),['批次','对应关系'])
        for title in ('采购确认：如何检查批次与样本','如何明确原料需求'):
            lines=title_lines(title)
            self.assertEqual(''.join(lines),title)
            self.assertNotIn(lines[-1][0],'，。！？；：、,.!?;:')

if __name__ == '__main__': unittest.main()
