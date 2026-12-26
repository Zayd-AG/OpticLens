from services.analysis.change_point import estimate_onset


def test_change_point_reuses_cusum_and_abstains_when_silent():
    baseline=[-1.,1.]*20
    current=[-1.,1.]*12+[4.,5.]*12
    result=estimate_onset(baseline,current)
    assert result.status=='detected'
    assert result.onset_index is not None
    assert 22 <= result.onset_index <= 26
    assert result.first_alarm_index >= result.onset_index
    assert estimate_onset(baseline,[-1.,1.]*12).status=='no_detected_change'
    assert estimate_onset(baseline,[1.]*4).status=='insufficient_data'
