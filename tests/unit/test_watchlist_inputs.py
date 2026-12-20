from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
import pytest

from app.api.v1.watchlist import WatchlistInput


def test_watchlist_preserves_letters_and_normalizes_only_spacing():
    entry = WatchlistInput(plate_number='ka 03-do 1234', reason='Approved local test')
    assert entry.plate_number == 'KA03DO1234'


@pytest.mark.parametrize('plate,reason', [('%ABC123', 'test'), ('AB', 'test'), ('KA03AB1234', '   ')])
def test_invalid_watchlist_inputs_are_rejected(plate, reason):
    with pytest.raises(ValidationError): WatchlistInput(plate_number=plate, reason=reason)


def test_expiry_requires_a_future_aware_time():
    with pytest.raises(ValidationError):
        WatchlistInput(plate_number='KA03AB1234', reason='test', expires_at=datetime.now())
    with pytest.raises(ValidationError):
        WatchlistInput(plate_number='KA03AB1234', reason='test', expires_at=datetime.now(timezone.utc)-timedelta(hours=1))
    assert WatchlistInput(plate_number='KA03AB1234', reason='test', expires_at=datetime.now(timezone.utc)+timedelta(hours=1)).expires_at
