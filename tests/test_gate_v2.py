"""Risk routing, dependency gates, clean review and target-delivery regressions."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('gate_v2', Path(__file__).resolve().parents[1] / 'scripts/stage_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def state_for(level='medium'):
    state = {'schema_version': 2, 'project': 'sample', 'cycle': 'C2', 'unit': 'U1',
             'controller': 'root', 'status': 'active',
             'risk': {'level': level, 'basis': 'Affected contracts and side effects assessed',
                      'signals': ['inventory'] if level == 'high' else []},
             'inputs': {'intent': {'revision': 'i1', 'cycle': 'C2', 'status': 'accepted',
                                   'accepted_by': 'root', 'record': 'brief.md', 'based_on': {}}},
             'grants': [], 'human_decisions': []}
    if level != 'low':
        state['inputs']['solution'] = {'revision': 's1', 'cycle': 'C2', 'status': 'accepted',
                                       'accepted_by': 'root', 'record': 'solution.md',
                                       'based_on': {'intent': 'i1'}}
    if level == 'high':
        state['human_decisions'] = [{'id': 'H1', 'kind': 'specialist', 'status': 'resolved',
                                     'blocks': ['implement'], 'record': 'teacher/design.md',
                                     'based_on': {'intent': 'i1', 'solution': 's1'}}]
    return state


def task_for(state, operation='implement'):
    phase = {'clarify': 1, 'design': 2, 'investigate': 2, 'implement': 3, 'deploy': 4}[operation]
    task = {'schema_version': 2, 'project': state['project'], 'cycle': state['cycle'],
            'unit': state['unit'], 'id': 'T2', 'revision': '1', 'phase': phase,
            'operation': operation, 'executor': 'worker', 'authorized_by': 'root',
            'allowed_write_paths': ['src/'] if operation == 'implement' else ['notes/'],
            'based_on': {k: v['revision'] for k, v in state['inputs'].items()},
            'verification_plan': 'checks.md', 'isolated': True,
            'evidence_goal': 'Check component compatibility', 'stop_condition': 'One bounded fixture'}
    if operation == 'deploy':
        task.update(candidate=state['release']['candidate'], target=state['release']['target'])
    return task


def grant(state, task):
    fields = ['unit', 'id', 'revision', 'phase', 'operation', 'executor', 'allowed_write_paths', 'based_on']
    fields += {'implement': ['verification_plan'],
               'investigate': ['isolated', 'evidence_goal', 'stop_condition'],
               'deploy': ['candidate', 'target']}.get(task['operation'], [])
    state['grants'] = [{k: copy.deepcopy(task[k]) for k in fields}]


def delivery_pair(level='medium'):
    state = state_for(level)
    state['delivery'] = {'candidate': 'app1_config1', 'author': 'worker', 'frozen': True,
                         'based_on': {k: v['revision'] for k, v in state['inputs'].items()},
                         'required_checks': ['targeted']}
    review = {'schema_version': 2, 'project': 'sample', 'cycle': 'C2', 'unit': 'U1',
              'candidate': 'app1_config1', 'reviewer': 'independent', 'context': 'clean',
              'scope': 'complete', 'scope_record': 'review.md#coverage', 'verdict': 'approve',
              'based_on': {k: v['revision'] for k, v in state['inputs'].items()},
              'diff_record': 'diff.patch', 'requirements_record': 'brief.md',
              'test_results_record': 'checks.txt', 'findings': [],
              'checks': [{'id': 'targeted', 'result': 'passed', 'record': 'checks.txt'}]}
    if level == 'high':
        review['specialist_record'] = 'teacher/code-review.md'
    state['delivery']['review'] = copy.deepcopy(review)
    return state, review


def release_pair():
    state, _ = delivery_pair()
    state['release'] = {'candidate': 'app1_config1', 'target': 'staging-proxy',
                        'authorized_by': 'root', 'authorization_record': 'release-authority.md',
                        'requirements_record': 'acceptance.md',
                        'required_journeys': [{'id': 'claim', 'steps': ['entry', 'redeem', 'order', 'lookup']}],
                        'required_checks': ['wrong-origin-rejected', 'same-order']}
    receipt = {'schema_version': 2, 'project': 'sample', 'cycle': 'C2', 'unit': 'U1',
               'candidate': 'app1_config1', 'target': 'staging-proxy',
               'based_on': {k: v['revision'] for k, v in state['inputs'].items()},
               'via_target_entry': True, 'uses_real_request_shapes': True,
               'journeys': [{'id': 'claim', 'steps': ['entry', 'redeem', 'order', 'lookup'],
                             'result': 'passed', 'record': 'public.json'}],
               'checks': [{'id': x, 'result': 'passed', 'record': 'public.json'}
                          for x in state['release']['required_checks']]}
    return state, receipt


class V2Tests(unittest.TestCase):
    def allowed(self, state, task=None, **kw):
        result = gate.validate(state, task, **kw)
        self.assertTrue(result['allowed'], result)
        return result

    def blocked(self, state, task=None, code=None, **kw):
        result = gate.validate(state, task, **kw)
        self.assertFalse(result['allowed'], result)
        if code:
            self.assertIn(code, [x['code'] for x in result['reasons']], result)

    def test_low_risk_uses_brief_without_full_solution(self):
        s = state_for('low')
        self.allowed(s, task_for(s), actor='root')

    def test_medium_and_high_need_current_solution(self):
        for level in ('medium', 'high'):
            s = state_for(level)
            del s['inputs']['solution']
            self.blocked(s, task_for(s), 'INPUT_NOT_ACCEPTED', actor='root')

    def test_inventory_cannot_be_downgraded_by_small_diff(self):
        s = state_for('low')
        s['risk']['signals'] = ['inventory']
        self.blocked(s, task_for(s), 'RISK_UNDERRATED', actor='root')

    def test_undeclared_risk_has_no_default_low_class(self):
        s = state_for()
        del s['risk']
        self.blocked(s, task_for(s), 'INVALID_INPUT', actor='root')

    def test_unaccepted_business_does_not_allow_product_implementation(self):
        s = state_for()
        s['inputs']['intent']['status'] = 'draft'
        self.blocked(s, task_for(s), 'INPUT_NOT_ACCEPTED', actor='root')

    def test_bounded_investigation_can_precede_frozen_design(self):
        s = state_for()
        s['inputs']['intent']['status'] = 'draft'
        s['inputs']['solution']['status'] = 'draft'
        self.allowed(s, task_for(s, 'investigate'), actor='root')

    def test_investigation_requires_isolation_goal_and_stop(self):
        for key, value in [('isolated', False), ('evidence_goal', ''), ('stop_condition', '')]:
            s = state_for()
            t = task_for(s, 'investigate')
            t[key] = value
            self.blocked(s, t, 'UNBOUNDED_INVESTIGATION', actor='root')

    def test_high_risk_requires_bound_specialist_decision(self):
        s = state_for('high')
        self.allowed(s, task_for(s), actor='root')
        s['human_decisions'] = []
        self.blocked(s, task_for(s), 'HUMAN_SPECIALIST_REQUIRED', actor='root')

    def test_human_condition_only_blocks_its_operations(self):
        s = state_for()
        s['human_decisions'] = [{'id': 'D1', 'kind': 'business', 'status': 'pending',
                                 'blocks': ['implement'], 'record': 'decision.md', 'based_on': {}}]
        self.blocked(s, task_for(s), 'HUMAN_DECISION_PENDING', actor='root')
        self.allowed(s, task_for(s, 'investigate'), actor='root')

    def test_stale_solution_or_task_binding_blocks(self):
        s = state_for()
        t = task_for(s)
        s['inputs']['intent']['revision'] = 'i2'
        self.blocked(s, t, 'STALE_INPUT', actor='root')

    def test_another_unit_can_continue_with_disjoint_writes(self):
        s = state_for()
        other = task_for(s)
        other.update(unit='U2', id='other', allowed_write_paths=['other/'])
        grant(s, other)
        self.allowed(s, task_for(s), actor='root')

    def test_overlapping_writes_and_upstream_edit_are_blocked(self):
        s = state_for()
        other = task_for(s)
        other.update(unit='U2', id='other', allowed_write_paths=['src/shared/'])
        grant(s, other)
        self.blocked(s, task_for(s), 'WRITE_CONFLICT', actor='root')
        other = task_for(s, 'design')
        other['id'] = 'edit-solution'
        grant(s, other)
        self.blocked(s, task_for(s), 'UPSTREAM_EDIT_ACTIVE', actor='root')

    def test_active_implementation_also_blocks_new_upstream_edit(self):
        for operation in ('design', 'clarify'):
            s = state_for()
            grant(s, task_for(s))
            t = task_for(s, operation)
            t['id'] = 'change-contract'
            self.blocked(s, t, 'UPSTREAM_EDIT_ACTIVE', actor='root')

    def test_specialist_decision_order_does_not_change_authority(self):
        s = state_for('high')
        complete = s['human_decisions'][0]
        partial = copy.deepcopy(complete)
        partial.update(id='H2', based_on={'intent': 'i1'})
        for decisions in ([complete, partial], [partial, complete]):
            s['human_decisions'] = decisions
            self.allowed(s, task_for(s), actor='root')
        s['human_decisions'] = [partial]
        self.blocked(s, task_for(s), 'HUMAN_SPECIALIST_REQUIRED', actor='root')

    def test_execute_needs_exact_grant_including_write_scope(self):
        s = state_for()
        t = task_for(s)
        grant(s, t)
        self.allowed(s, t, mode='execute', actor='worker')
        t['allowed_write_paths'] = ['extra/']
        self.blocked(s, t, 'GRANT_MISMATCH', mode='execute', actor='worker')

    def test_freeze_and_pause_stop_unapproved_edits(self):
        s, _ = delivery_pair()
        self.blocked(s, task_for(s), 'DELIVERY_FROZEN', actor='root')
        s = state_for()
        s['status'] = 'paused'
        self.blocked(s, task_for(s), 'WORKFLOW_PAUSED', actor='root')

    def test_same_author_or_inherited_context_is_not_independent_review(self):
        for field, value in [('reviewer', 'worker'), ('context', 'inherited')]:
            s, r = delivery_pair()
            r[field] = value
            self.blocked(s, mode='review', actor=r['reviewer'], receipt=r, code='REVIEW_NOT_INDEPENDENT')

    def test_nits_do_not_block_but_confirmed_blockers_do(self):
        s, r = delivery_pair()
        r['findings'] = [{'id': 'F1', 'severity': 'nit', 'status': 'open'}]
        self.allowed(s, mode='review', actor='independent', receipt=r)
        r['findings'][0]['severity'] = 'blocker'
        self.blocked(s, mode='review', actor='independent', receipt=r, code='REVIEW_UNRESOLVED')

    def test_changed_candidate_and_missing_check_invalidate_review(self):
        s, r = delivery_pair()
        r['candidate'] = 'old'
        self.blocked(s, mode='review', actor='independent', receipt=r, code='CANDIDATE_MISMATCH')
        s, r = delivery_pair()
        r['checks'] = []
        self.blocked(s, mode='review', actor='independent', receipt=r, code='REQUIRED_CHECK_UNPASSED')

    def test_old_review_is_stale_after_acceptance_input_changes(self):
        s, r = release_pair()
        s['inputs']['intent']['revision'] = 'i2'
        s['inputs']['solution']['based_on']['intent'] = 'i2'
        s['delivery']['based_on']['intent'] = 'i2'
        r['based_on']['intent'] = 'i2'
        self.blocked(s, mode='release', actor='root', receipt=r, code='STALE_INPUT')

    def test_old_target_receipt_is_stale_even_when_review_is_current(self):
        s, r = release_pair()
        s['inputs']['intent']['revision'] = 'i2'
        s['inputs']['solution']['based_on']['intent'] = 'i2'
        s['delivery']['based_on']['intent'] = 'i2'
        s['delivery']['review']['based_on']['intent'] = 'i2'
        self.blocked(s, mode='release', actor='root', receipt=r, code='STALE_INPUT')

    def test_high_risk_final_review_needs_specialist_evidence(self):
        s, r = delivery_pair('high')
        del r['specialist_record']
        self.blocked(s, mode='review', actor='independent', receipt=r, code='SPECIALIST_REVIEW_MISSING')

    def test_deploy_for_validation_does_not_require_future_public_receipt(self):
        s, _ = release_pair()
        self.allowed(s, task_for(s, 'deploy'), actor='root')

    def test_deploy_needs_explicit_authority_and_accepted_review(self):
        s, _ = release_pair()
        s['release']['authorization_record'] = ''
        self.blocked(s, task_for(s, 'deploy'), 'RELEASE_AUTHORITY_MISSING', actor='root')
        s, _ = release_pair()
        del s['delivery']['review']
        self.blocked(s, task_for(s, 'deploy'), 'REVIEW_MISSING', actor='root')

    def test_entry_200_does_not_release_complete_claim_flow(self):
        s, r = release_pair()
        r['journeys'][0]['steps'] = ['entry']
        self.blocked(s, mode='release', actor='root', receipt=r, code='INCOMPLETE_JOURNEY')

    def test_real_target_and_current_config_are_required(self):
        for key, value, code in [('via_target_entry', False, 'TARGET_PATH_UNVERIFIED'),
                                  ('uses_real_request_shapes', False, 'TARGET_PATH_UNVERIFIED'),
                                  ('candidate', 'old-config', 'CANDIDATE_MISMATCH')]:
            s, r = release_pair()
            r[key] = value
            self.blocked(s, mode='release', actor='root', receipt=r, code=code)

    def test_complete_release_is_allowed_and_inputs_are_untouched(self):
        s, r = release_pair()
        before = copy.deepcopy((s, r))
        self.allowed(s, mode='release', actor='root', receipt=r)
        self.assertEqual((s, r), before)

    def test_mixed_or_unknown_schema_does_not_silently_migrate(self):
        s = state_for()
        t = task_for(s)
        t['schema_version'] = 1
        self.blocked(s, t, 'INVALID_INPUT', actor='root')
        s['schema_version'] = 99
        self.blocked(s, t, 'INVALID_INPUT', actor='root')

    def test_old_phase_number_cannot_mean_new_implementation(self):
        s = state_for()
        t = task_for(s)
        t['phase'] = 4
        self.blocked(s, t, 'INVALID_INPUT', actor='root')

    def test_stale_specialist_decision_is_not_current_authority(self):
        s = state_for('high')
        s['human_decisions'][0]['based_on']['solution'] = 'old'
        self.blocked(s, task_for(s), 'HUMAN_SPECIALIST_REQUIRED', actor='root')

    def test_malformed_delivery_and_active_grant_return_data_errors(self):
        s = state_for()
        s['delivery'] = []
        self.blocked(s, task_for(s), 'INVALID_INPUT', actor='root')
        s = state_for()
        t = task_for(s)
        grant(s, t)
        s['grants'][0]['phase'] = '3'
        self.blocked(s, t, 'INVALID_INPUT', actor='root')

    def test_v2_review_cli_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            s, r = delivery_pair()
            (root/'state.json').write_text(json.dumps(s))
            (root/'receipt.json').write_text(json.dumps(r))
            cmd = [sys.executable, str(Path(gate.__file__)), '--state', str(root/'state.json'),
                   '--receipt', str(root/'receipt.json'), '--mode', 'review', '--actor', 'independent']
            result = subprocess.run(cmd, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)['allowed'])

    def test_execute_cannot_change_verification_or_investigation_contract(self):
        for operation, key, value in [
            ('implement', 'verification_plan', 'weaker-checks.md'),
            ('investigate', 'evidence_goal', 'Check an unrelated service'),
            ('investigate', 'stop_condition', 'Retry without limit'),
        ]:
            with self.subTest(operation=operation, field=key):
                s = state_for()
                t = task_for(s, operation)
                grant(s, t)
                self.allowed(s, t, mode='execute', actor='worker')
                t[key] = value
                self.blocked(s, t, 'GRANT_MISMATCH', mode='execute', actor='worker')

    def test_execute_requires_operation_fields_in_grant(self):
        s = state_for()
        t = task_for(s)
        grant(s, t)
        del s['grants'][0]['verification_plan']
        self.blocked(s, t, 'INVALID_INPUT', mode='execute', actor='worker')

    def test_incomplete_investigation_cli_returns_structured_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for field in ('isolated', 'evidence_goal', 'stop_condition'):
                for mode, actor in [('dispatch', 'root'), ('execute', 'worker')]:
                    with self.subTest(field=field, mode=mode):
                        s = state_for()
                        t = task_for(s, 'investigate')
                        grant(s, t)
                        del t[field]
                        (root/'state.json').write_text(json.dumps(s))
                        (root/'task.json').write_text(json.dumps(t))
                        cmd = [sys.executable, str(Path(gate.__file__)), '--state', str(root/'state.json'),
                               '--task', str(root/'task.json'), '--mode', mode, '--actor', actor]
                        result = subprocess.run(cmd, text=True, capture_output=True)
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertTrue(result.stdout.strip(), result.stderr)
                        output = json.loads(result.stdout)
                        self.assertFalse(output['allowed'])
                        self.assertIn('UNBOUNDED_INVESTIGATION', [x['code'] for x in output['reasons']])
                        self.assertTrue(output['input_digest'])
                        self.assertEqual(result.stderr, '')

    def test_deploy_task_is_bound_to_candidate_and_target(self):
        for field, value in [('candidate', 'different-app'), ('target', 'production')]:
            with self.subTest(field=field):
                s, _ = release_pair()
                t = task_for(s, 'deploy')
                t[field] = value
                self.blocked(s, t, 'DEPLOY_BINDING_MISMATCH', actor='root')

    def test_deploy_cannot_switch_target_under_existing_grant(self):
        s, _ = release_pair()
        t = task_for(s, 'deploy')
        grant(s, t)
        self.allowed(s, t, mode='execute', actor='worker')
        s['release']['target'] = t['target'] = 'production'
        self.blocked(s, t, 'GRANT_MISMATCH', mode='execute', actor='worker')

    def test_partial_or_negative_review_cannot_accept_delivery(self):
        for field, value in [('scope', 'partial'), ('verdict', 'request_changes'),
                             ('verdict', 'needs_specialist')]:
            with self.subTest(field=field, value=value):
                s, r = delivery_pair()
                r[field] = value
                self.blocked(s, mode='review', actor='independent', receipt=r,
                             code='REVIEW_NOT_APPROVED')
                s['delivery']['review'] = r
                self.blocked(s, task_for(s, 'implement'), code='DELIVERY_FROZEN', actor='root')
                s, target = release_pair()
                s['delivery']['review'][field] = value
                self.blocked(s, mode='release', actor='root', receipt=target,
                             code='REVIEW_NOT_APPROVED')

    def test_review_requires_explicit_coverage_and_verdict(self):
        for field in ('scope', 'scope_record', 'verdict'):
            with self.subTest(field=field):
                s, r = delivery_pair()
                del r[field]
                self.blocked(s, mode='review', actor='independent', receipt=r,
                             code='INVALID_INPUT')

    def test_approved_review_with_optional_comments_remains_allowed(self):
        s, r = delivery_pair()
        r['verdict'] = 'approve_with_comments'
        r['findings'] = [{'id': 'F1', 'severity': 'optional', 'status': 'open'}]
        self.allowed(s, mode='review', actor='independent', receipt=r)

    def test_review_finding_ids_are_unique(self):
        s, r = delivery_pair()
        r['findings'] = [{'id': 'F1', 'severity': 'nit', 'status': 'open'}] * 2
        self.blocked(s, mode='review', actor='independent', receipt=r, code='INVALID_INPUT')

    def test_decisive_question_cannot_be_waived(self):
        s, r = delivery_pair()
        r['findings'] = [{'id': 'F1', 'severity': 'question', 'status': 'waived',
                           'record': 'accept-unknown.md'}]
        self.blocked(s, mode='review', actor='independent', receipt=r, code='REVIEW_UNRESOLVED')

    def test_declared_delivery_dependencies_must_be_accepted_and_reviewed(self):
        s, r = delivery_pair('low')
        s['inputs']['contract'] = {'revision': 'c1', 'cycle': 'C2', 'status': 'draft',
                                   'accepted_by': 'root', 'record': 'contract.md', 'based_on': {}}
        s['delivery']['based_on']['contract'] = r['based_on']['contract'] = 'c1'
        self.blocked(s, mode='review', actor='independent', receipt=r, code='INPUT_NOT_ACCEPTED')
        s['inputs']['contract']['status'] = 'accepted'
        self.allowed(s, mode='review', actor='independent', receipt=r)
        del r['based_on']['contract']
        self.blocked(s, mode='review', actor='independent', receipt=r, code='STALE_INPUT')

    def test_transitive_dependency_acceptance_and_cycles(self):
        s = state_for()
        s['inputs']['contract'] = {'revision': 'c1', 'cycle': 'C2', 'status': 'draft',
                                   'accepted_by': 'root', 'record': 'contract.md', 'based_on': {}}
        s['inputs']['solution']['based_on']['contract'] = 'c1'
        t = task_for(s)
        del t['based_on']['contract']
        self.blocked(s, t, 'INPUT_NOT_ACCEPTED', actor='root')
        s['inputs']['contract']['status'] = 'accepted'
        self.allowed(s, t, actor='root')
        s['inputs']['contract']['based_on'] = {'solution': 's1'}
        self.blocked(s, t, 'INPUT_DEPENDENCY_CYCLE', actor='root')

    def test_null_revision_cannot_bind_investigation_input(self):
        s = state_for()
        s['inputs']['intent']['revision'] = None
        t = task_for(s, 'investigate')
        self.blocked(s, t, 'INVALID_INPUT', actor='root')

    def test_target_receipt_covers_declared_delivery_dependencies(self):
        s, r = release_pair()
        s['inputs']['contract'] = {'revision': 'c1', 'cycle': 'C2', 'status': 'accepted',
                                   'accepted_by': 'root', 'record': 'contract.md', 'based_on': {}}
        s['delivery']['based_on']['contract'] = 'c1'
        s['delivery']['review']['based_on']['contract'] = 'c1'
        self.blocked(s, mode='release', actor='root', receipt=r, code='STALE_INPUT')
        r['based_on']['contract'] = 'c1'
        self.allowed(s, mode='release', actor='root', receipt=r)


if __name__ == '__main__':
    unittest.main()
