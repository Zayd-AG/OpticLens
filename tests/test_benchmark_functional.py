from scripts.benchmark_api_model import functional_result


def test_http_200_with_unavailable_ingestion_is_a_functional_failure():
    assert functional_result('/dashboard/ingestion', 200,
        {'warehouse': {'status': 'unavailable'}}) == (False, 'warehouse_unavailable')
    assert functional_result('/dashboard/ingestion', 200,
        {'warehouse': {'status': 'available', 'attempts': 2,
                       'unique_attempts': 2, 'invalid_attempts': 0,
                       'metadata_completeness': {'measurements': 2}}}) == (True, None)
    assert functional_result('/dashboard/ingestion', 503, {}) == (False, 'http_error')


def test_required_page_and_operational_fields():
    assert functional_result('/dashboard/overview', 200, {}) == (False, 'missing_operational_summary')
    summary = {'operational': {'instruments': 2}}
    assert functional_result('/dashboard/overview', 200, summary) == (
        False, 'overview_ingestion_unavailable')
    assert functional_result('/dashboard/overview', 200, {**summary, 'ingestion': {
        'status': 'unavailable'}}) == (False, 'overview_ingestion_unavailable')
    assert functional_result('/dashboard/overview', 200, {**summary, 'ingestion': {
        'status': 'available'}}) == (True, None)
    assert functional_result('/dashboard/instruments?limit=25', 200, {'items': []}) == (True, None)
    assert functional_result('/dashboard/instruments?limit=25', 200, []) == (False, 'invalid_schema')
