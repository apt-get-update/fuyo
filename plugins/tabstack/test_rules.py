# The tag rules' tests: python3 -m unittest discover -s plugins/tabstack (inside make test).
import unittest

import rules


def cat(id_, name, *patterns):
    return {'id': id_, 'name': name, 'color': '', 'patterns': list(patterns)}


class TestRules(unittest.TestCase):
    def test_matches(self):
        self.assertTrue(rules.matches('https://x.test/a', 'https://x.test/a'))
        self.assertFalse(rules.matches('https://x.test/a', 'https://x.test/ab'))
        self.assertTrue(rules.matches('https://x.test/a*', 'https://x.test/ab'))
        self.assertFalse(rules.matches('https://x.test/a*', 'https://x.test/b'))

    def test_specificity(self):
        self.assertGreater(rules.specificity('https://x.test/a'), rules.specificity('https://x.test/a*'))
        self.assertGreater(rules.specificity('https://x.test/ab*'), rules.specificity('https://x.test/a*'))

    def test_tab_cats(self):
        cats = [cat('g', 'github', 'https://github.com/*'),
                cat('a', 'apt', 'https://github.com/apt-get-update/*')]
        ms = rules.tab_cats('https://github.com/apt-get-update/fuyo', cats)
        self.assertEqual([c['id'] for c in ms], ['g', 'a'])
        self.assertEqual(rules.tab_cats('https://elsewhere.test/', cats), [])

    def test_best_cat_group_beats_lone(self):
        # dragon on ryugin alone, apt on the owner, github on the whole site
        cats = [cat('g', 'github', 'https://github.com/*'),
                cat('d', 'dragon', 'https://github.com/apt-get-update/ryugin'),
                cat('a', 'apt', 'https://github.com/apt-get-update/*')]
        ryugin = 'https://github.com/apt-get-update/ryugin'
        self.assertEqual(rules.best_cat(ryugin, cats, {'g': 1, 'd': 1, 'a': 1})['id'], 'd')
        self.assertEqual(rules.best_cat(ryugin, cats, {'g': 2, 'd': 1, 'a': 2})['id'], 'a')
        # the broad site tag never swallows the owner's group, however many tabs it has
        self.assertEqual(rules.best_cat(ryugin, cats, {'g': 30, 'd': 1, 'a': 2})['id'], 'a')

    def test_best_cat_tie(self):
        cats = [cat('x', 'x', 'https://x.test/a*'), cat('y', 'y', 'https://x.test/a*')]
        self.assertEqual(rules.best_cat('https://x.test/ab', cats, {'x': 2, 'y': 3})['id'], 'y')
        self.assertEqual(rules.best_cat('https://x.test/ab', cats, {'x': 2, 'y': 2})['id'], 'x')

    def test_stack_patterns(self):
        same = ['https://github.com/a/ryugin', 'https://github.com/a/fuyo']
        self.assertEqual(rules.stack_patterns(same), ['https://github.com/a/*'])
        mixed = ['https://github.com/a/x', 'https://other.test/y']
        self.assertEqual(rules.stack_patterns(mixed), mixed)
        self.assertEqual(rules.stack_patterns(['https://x.test/a']), ['https://x.test/a'])

    def test_stack_scopes(self):
        urls = ['https://github.com/apt-get-update/ryugin', 'https://github.com/apt-get-update/fuyo']
        s = rules.stack_scopes(urls)
        self.assertEqual(s[0], ('apt-get-update/*', 'https://github.com/apt-get-update/*', 2))
        self.assertNotIn('https://github.com/apt-get-update/ryugin', [p for _, p, _ in s])
        lone = rules.stack_scopes(['https://x.test/a'])
        self.assertEqual(lone[0], ('This page', 'https://x.test/a', 1))

    def test_scopes(self):
        s = rules.scopes('https://github.com/apt-get-update/ryugin')
        self.assertEqual(s[0], ('This page', 'https://github.com/apt-get-update/ryugin'))
        pats = [p for _, p in s]
        self.assertIn('https://github.com/apt-get-update/ryugin*', pats)
        self.assertIn('https://github.com/apt-get-update/*', pats)
        self.assertIn('https://github.com/*', pats)
        self.assertEqual(len(pats), len(set(pats)))
        self.assertIn('https://hermesconduit.app/*', [p for _, p in rules.scopes('https://hermesconduit.app/desktop/')])
        self.assertEqual(rules.scopes('about:blank'), [('This page', 'about:blank')])


if __name__ == '__main__':
    unittest.main()
