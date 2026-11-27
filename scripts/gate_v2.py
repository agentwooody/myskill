"""Dependency and evidence checks for the risk-based delivery protocol (v2)."""
from pathlib import PurePosixPath
from legacy_v1_gate import InvalidInput, obj, text, items, names, indexed

OPERATIONS = {'clarify': 1, 'design': 2, 'investigate': 2, 'implement': 3, 'deploy': 4}
HIGH = {'authorization', 'inventory', 'award', 'payment', 'migration', 'irreversible-data'}
MEDIUM = {'business-flow', 'shared-api', 'new-dependency', 'shared-ui', 'proxy-config'}
GRANT_FIELDS = ('unit', 'id', 'revision', 'phase', 'operation', 'executor', 'allowed_write_paths', 'based_on')
OPERATION_FIELDS = {'implement': ('verification_plan',),
                    'investigate': ('isolated', 'evidence_goal', 'stop_condition'),
                    'deploy': ('candidate', 'target')}


def identity(record, label):
    obj(record, label)
    if type(record.get('schema_version')) is not int or record['schema_version'] != 2:
        raise InvalidInput(f'{label}.schema_version 必须为整数2，不能混用旧阶段')
    for key in ('project', 'cycle', 'unit'):
        text(record.get(key), f'{label}.{key}')


def paths(value):
    result = names(value, 'allowed_write_paths', nonempty=True)
    for path in result:
        parts = PurePosixPath(path).parts
        if (not parts or path.startswith('/') or path in ('.', './') or '..' in parts
                or any(c in path for c in '*?[]\\:\n\r\x00')):
            raise InvalidInput('写范围须为明确的项目内相对文件或目录，不接受上跳、绝对路径或通配符')
    return result


def overlaps(a, b):
    a, b = PurePosixPath(a), PurePosixPath(b)
    return a == b or a in b.parents or b in a.parents


def validate(state, task=None, *, mode='dispatch', actor='', receipt=None):
    reasons = []

    def block(code, message):
        reasons.append({'code': code, 'message': message})

    try:
        identity(state, 'state')
        text(actor, 'actor')
        controller = text(state.get('controller'), 'controller')
        if state.get('status') not in ('active', 'paused'):
            raise InvalidInput('state.status 必须为active/paused')
        if mode not in ('dispatch', 'execute', 'review', 'release'):
            raise InvalidInput('mode无效')
        if state['status'] == 'paused':
            block('WORKFLOW_PAUSED', '当前工作单元已暂停')
        risk = obj(state.get('risk'), 'risk')
        level = risk.get('level')
        if level not in ('low', 'medium', 'high'):
            raise InvalidInput('风险等级必须明确为low/medium/high')
        text(risk.get('basis'), 'risk.basis')
        signals = set(names(risk.get('signals'), 'risk.signals'))
        if signals & HIGH and level != 'high' or signals & MEDIUM and level == 'low':
            block('RISK_UNDERRATED', '声明的影响不支持当前低风险分类；按事实重新分级')
        inputs = obj(state.get('inputs'), 'inputs')
        grants = items(state.get('grants'), 'grants')
        decisions = items(state.get('human_decisions'), 'human_decisions')

        def same(record):
            identity(record, 'task/receipt')
            if any(record[k] != state[k] for k in ('project', 'cycle', 'unit')):
                block('IDENTITY_MISMATCH', '项目/轮次/工作单元不一致')

        def bound(mapping, required=()):
            obj(mapping, 'based_on')
            valid = True
            for key, revision in mapping.items():
                text(key, 'based_on input name')
                text(revision, f'based_on.{key}')
            for key in sorted(set(mapping) | set(required)):
                current = obj(inputs.get(key, {}), f'inputs.{key}')
                if (key not in mapping or mapping[key] != current.get('revision')
                        or current.get('cycle') != state['cycle']):
                    block('STALE_INPUT', f'{key}缺绑定、已变化或不属于本轮')
                    valid = False
            return valid

        checked_inputs, checking_inputs = set(), set()

        def need(key):
            if key in checking_inputs:
                block('INPUT_DEPENDENCY_CYCLE', f'{key}的接受依据存在循环依赖')
                return
            if key in checked_inputs:
                return
            value = obj(inputs.get(key, {}), f'inputs.{key}')
            if (value.get('status') != 'accepted' or value.get('cycle') != state['cycle']
                    or not isinstance(value.get('revision'), str) or not value['revision'].strip()
                    or not isinstance(value.get('accepted_by'), str) or not value['accepted_by'].strip()
                    or not isinstance(value.get('record'), str) or not value['record'].strip()):
                block('INPUT_NOT_ACCEPTED', f'{key}未在本轮有效接受')
                return
            dependencies = value.get('based_on')
            bound(dependencies, ('intent',) if key == 'solution' else ())
            checking_inputs.add(key)
            for dependency in sorted(set(dependencies) | ({'intent'} if key == 'solution' else set())):
                need(dependency)
            checking_inputs.remove(key)
            checked_inputs.add(key)

        required = ['intent'] if level == 'low' else ['intent', 'solution']

        def human_conditions(operation):
            specialist = False
            for decision in decisions:
                obj(decision, 'human_decision')
                text(decision.get('id'), 'decision.id')
                if decision.get('kind') not in ('business', 'specialist', 'release'):
                    raise InvalidInput('decision.kind无效')
                blocks = names(decision.get('blocks'), 'decision.blocks', nonempty=True)
                if any(x not in (*OPERATIONS, 'review', 'release') for x in blocks):
                    raise InvalidInput('decision.blocks操作无效')
                if decision.get('status') not in ('pending', 'resolved'):
                    raise InvalidInput('decision.status无效')
                if operation not in blocks:
                    continue
                if decision['status'] == 'pending':
                    block('HUMAN_DECISION_PENDING', f"决定{decision['id']}尚未解决，只阻断其声明操作")
                else:
                    text(decision.get('record'), 'decision.record')
                    is_current = bound(decision.get('based_on'))
                    if decision['kind'] == 'specialist' and is_current:
                        specialist = specialist or all(
                            decision['based_on'].get(k) == inputs.get(k, {}).get('revision')
                            and k in decision['based_on'] for k in required)
            if level == 'high' and operation == 'implement' and not specialist:
                block('HUMAN_SPECIALIST_REQUIRED', '高风险正式实现前须有绑定当前方案的技术老师决定')

        def checks(expected, observed):
            for key in names(expected, 'required_checks', nonempty=True):
                value = observed.get(key, {})
                if (value.get('result') != 'passed' or not isinstance(value.get('record'), str)
                        or not value['record'].strip()):
                    block('REQUIRED_CHECK_UNPASSED', f'必要检查{key}缺通过结果或原件')

        def review(value, check_actor=False):
            delivery = obj(state.get('delivery'), 'delivery')
            if not isinstance(value, dict):
                block('REVIEW_MISSING', '缺当前冻结交付的独立审查原件')
                return
            same(value)
            delivery_inputs = obj(delivery.get('based_on'), 'delivery.based_on')
            review_inputs = obj(value.get('based_on'), 'review.based_on')
            for key in sorted(set(required) | set(delivery_inputs) | set(review_inputs)):
                need(key)
            bound(delivery_inputs, required)
            bound(review_inputs, set(required) | set(delivery_inputs))
            candidate = text(delivery.get('candidate'), 'delivery.candidate')
            author = text(delivery.get('author'), 'delivery.author')
            if delivery.get('frozen') is not True:
                block('DELIVERY_NOT_FROZEN', '受审交付尚未冻结')
            if value.get('candidate') != candidate:
                block('CANDIDATE_MISMATCH', '审查原件与当前代码/配置候选不同')
            reviewer = text(value.get('reviewer'), 'reviewer')
            if reviewer == author or value.get('context') != 'clean':
                block('REVIEW_NOT_INDEPENDENT', '审查须来自非作者的干净上下文')
            if check_actor and actor != reviewer:
                block('ACTOR_MISMATCH', '当前身份不是该审查者')
            if value.get('scope') not in ('complete', 'partial'):
                raise InvalidInput('review.scope须明确complete/partial')
            text(value.get('scope_record'), 'review.scope_record')
            if value.get('verdict') not in ('approve', 'approve_with_comments', 'request_changes', 'needs_specialist'):
                raise InvalidInput('review.verdict无效或缺失')
            if value['scope'] != 'complete' or value['verdict'] not in ('approve', 'approve_with_comments'):
                block('REVIEW_NOT_APPROVED', '审查覆盖不完整、要求返工或尚待专项判断')
            for key in ('diff_record', 'requirements_record', 'test_results_record'):
                text(value.get(key), key)
            checks(delivery.get('required_checks'), indexed(value.get('checks'), 'review.checks'))
            for finding in indexed(value.get('findings'), 'findings').values():
                severity, status = finding.get('severity'), finding.get('status')
                if severity not in ('blocker', 'important', 'question', 'nit', 'optional'):
                    raise InvalidInput('finding.severity无效')
                if status not in ('open', 'resolved', 'rejected', 'waived'):
                    raise InvalidInput('finding.status无效')
                if status != 'open':
                    text(finding.get('record'), 'finding disposition record')
                if (severity in ('blocker', 'question') and status == 'waived'
                        or severity in ('blocker', 'important', 'question') and status == 'open'):
                    block('REVIEW_UNRESOLVED', f"发现{finding['id']}仍阻断当前接受")
            if level == 'high' and not (isinstance(value.get('specialist_record'), str) and value['specialist_record'].strip()):
                block('SPECIALIST_REVIEW_MISSING', '高风险候选缺技术老师针对风险机制的审查原件')

        def release_plan():
            release = obj(state.get('release'), 'release')
            delivery = obj(state.get('delivery'), 'delivery')
            if (release.get('authorized_by') != controller or not isinstance(release.get('authorization_record'), str)
                    or not release['authorization_record'].strip()):
                block('RELEASE_AUTHORITY_MISSING', '缺本次真实部署/发布授权记录')
            for key in ('candidate', 'target', 'requirements_record'):
                text(release.get(key), f'release.{key}')
            if release['candidate'] != delivery.get('candidate'):
                block('CANDIDATE_MISMATCH', '发布计划与冻结候选不同')
            journeys = indexed(release.get('required_journeys'), 'required_journeys')
            if not journeys:
                raise InvalidInput('交付须声明需求驱动的实际关键链')
            for journey in journeys.values():
                names(journey.get('steps'), 'journey.steps', nonempty=True)
            names(release.get('required_checks'), 'release.required_checks')
            review(delivery.get('review'))
            return release, journeys

        if mode in ('dispatch', 'execute'):
            same(task)
            for key in ('id', 'revision', 'executor', 'authorized_by'):
                text(task.get(key), key)
            operation = task.get('operation')
            if not isinstance(operation, str) or operation not in OPERATIONS:
                raise InvalidInput('task.operation无效')
            if type(task.get('phase')) is not int or task['phase'] != OPERATIONS[operation]:
                raise InvalidInput('phase与操作不符；旧阶段编号不能直接套用')
            scope = paths(task.get('allowed_write_paths'))
            bound(task.get('based_on'))
            if task['authorized_by'] != controller:
                block('UNAUTHORIZED_TASK', '任务签发者不是当前总控')
            if actor != (controller if mode == 'dispatch' else task['executor']):
                block('ACTOR_MISMATCH', '总控/执行者身份不符')
            human_conditions(operation)
            if operation == 'investigate':
                if (task.get('isolated') is not True or not isinstance(task.get('evidence_goal'), str)
                        or not task['evidence_goal'].strip() or not isinstance(task.get('stop_condition'), str)
                        or not task['stop_condition'].strip()):
                    block('UNBOUNDED_INVESTIGATION', '调查须有隔离范围、要验证的假设和停止条件')
            if operation in ('design', 'implement', 'deploy'):
                keys = ['intent'] if operation == 'design' else required
                for key in set(keys) | set(task['based_on']):
                    need(key)
                bound(task['based_on'], keys)
            if operation == 'implement':
                text(task.get('verification_plan'), 'verification_plan')
                if obj(state.get('delivery', {}), 'delivery').get('frozen') is True:
                    block('DELIVERY_FROZEN', '受审交付已冻结；返工须先有新卡并保留旧证据')
            if operation == 'deploy':
                release, _ = release_plan()
                for key in ('candidate', 'target'):
                    text(task.get(key), f'task.{key}')
                    if task[key] != release[key]:
                        block('DEPLOY_BINDING_MISMATCH', f'部署卡{key}与当前发布计划不符')
            fields = GRANT_FIELDS + OPERATION_FIELDS.get(operation, ())
            matches = 0
            for existing in grants:
                obj(existing, 'grant')
                for key in ('unit', 'id', 'revision', 'executor'):
                    text(existing.get(key), f'grant.{key}')
                old_operation = existing.get('operation')
                if (not isinstance(old_operation, str) or old_operation not in OPERATIONS
                        or type(existing.get('phase')) is not int
                        or existing['phase'] != OPERATIONS[old_operation]):
                    raise InvalidInput('活动grant的phase/operation无效')
                obj(existing.get('based_on'), 'grant.based_on')
                old_paths = paths(existing.get('allowed_write_paths'))
                for key in OPERATION_FIELDS.get(old_operation, ()):
                    if key == 'isolated':
                        if existing.get(key) is not True:
                            raise InvalidInput('grant.isolated须为true')
                    else:
                        text(existing.get(key), f'grant.{key}')
                if all(type(existing.get(k)) is type(task.get(k)) and existing.get(k) == task.get(k) for k in fields):
                    matches += 1
                    continue
                if existing['unit'] == task['unit'] and existing['id'] == task['id']:
                    block('GRANT_MISMATCH', '旧卡仍活动且版本/范围不符，不能静默扩权')
                if any(overlaps(a, b) for a in scope for b in old_paths):
                    block('WRITE_CONFLICT', '与已活动任务的写范围重叠')
                if (existing['unit'] == task['unit'] and (
                        operation == 'implement' and existing.get('operation') in ('clarify', 'design')
                        or existing.get('operation') == 'implement' and operation in ('clarify', 'design'))):
                    block('UPSTREAM_EDIT_ACTIVE', '当前依赖的需求/方案仍在修改')
            if matches > 1 or mode == 'execute' and matches != 1:
                block('GRANT_MISMATCH', '缺完全一致且唯一的有效执行卡')
        elif mode == 'review':
            human_conditions('review')
            review(receipt, check_actor=True)
        else:
            if actor != controller:
                block('ACTOR_MISMATCH', '交付裁定者不是当前总控')
            human_conditions('release')
            release, journeys = release_plan()
            same(receipt)
            receipt_inputs = obj(receipt.get('based_on'), 'receipt.based_on')
            for key in sorted(receipt_inputs):
                need(key)
            bound(receipt_inputs, set(required) | set(state['delivery']['based_on']))
            if receipt.get('candidate') != release['candidate']:
                block('CANDIDATE_MISMATCH', '目标证据不是当前应用/配置候选')
            if receipt.get('target') != release['target']:
                block('TARGET_MISMATCH', '目标环境不符')
            if receipt.get('via_target_entry') is not True or receipt.get('uses_real_request_shapes') is not True:
                block('TARGET_PATH_UNVERIFIED', '未证明实际入口/代理及真实请求形态')
            actual = indexed(receipt.get('journeys'), 'receipt.journeys')
            for key, journey in journeys.items():
                observed = actual.get(key, {})
                cursor = iter(items(observed.get('steps', []), 'actual.steps'))
                ordered = all(any(x == step for x in cursor) for step in journey['steps'])
                if (not ordered or observed.get('result') != 'passed'
                        or not isinstance(observed.get('record'), str) or not observed['record'].strip()):
                    block('INCOMPLETE_JOURNEY', f'关键链{key}未完整通过')
            expected = release['required_checks']
            if expected:
                checks(expected, indexed(receipt.get('checks'), 'receipt.checks'))
            else:
                indexed(receipt.get('checks'), 'receipt.checks')
        return {'allowed': not reasons, 'schema_version': 2, 'mode': mode, 'reasons': reasons}
    except InvalidInput as exc:
        return {'allowed': False, 'schema_version': 2, 'mode': mode, 'error': True,
                'reasons': [{'code': 'INVALID_INPUT', 'message': str(exc)}]}
