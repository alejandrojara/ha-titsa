"""Tests for the TITSA manual refresh button platform."""

from __future__ import annotations

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.titsa.const import (
    CONF_LINES,
    CONF_SCHEDULE_ENTITY,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DOMAIN,
    SUBENTRY_TYPE_STOP,
)


async def test_refresh_button_triggers_update_and_enforces_cooldown(
    hass: HomeAssistant,
    mock_titsa_network,
) -> None:
    """Pressing the refresh button refreshes arrivals and blocks immediate repeat presses."""
    mock_fetch, _ = mock_titsa_network
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TITSA",
        data={},
        subentries_data=[
            {
                "data": {
                    CONF_STOP_ID: "1580",
                    CONF_STOP_NAME: "Nuevo Obrero",
                    CONF_LINES: [],
                    CONF_SCHEDULE_ENTITY: None,
                },
                "subentry_type": SUBENTRY_TYPE_STOP,
                "title": "Nuevo Obrero (1580)",
                "unique_id": "1580",
            }
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert mock_fetch.call_count == 1
    subentry = next(iter(entry.subentries.values()))
    entity_registry = er.async_get(hass)
    button_id = entity_registry.async_get_entity_id(
        BUTTON_DOMAIN, DOMAIN, f"{subentry.subentry_id}_refresh"
    )
    assert button_id is not None

    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: button_id},
        blocking=True,
    )
    assert mock_fetch.call_count == 2

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: button_id},
            blocking=True,
        )
    assert mock_fetch.call_count == 2


async def test_refresh_button_stays_available_after_transient_error(
    hass: HomeAssistant,
    mock_titsa_network,
) -> None:
    """Refresh button remains available even when sensors turn unavailable so users can retry."""
    from custom_components.titsa.api import TitsaConnectionError

    mock_fetch, _ = mock_titsa_network
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TITSA",
        data={},
        subentries_data=[
            {
                "data": {
                    CONF_STOP_ID: "1580",
                    CONF_STOP_NAME: "Nuevo Obrero",
                    CONF_LINES: [],
                    CONF_SCHEDULE_ENTITY: None,
                },
                "subentry_type": SUBENTRY_TYPE_STOP,
                "title": "Nuevo Obrero (1580)",
                "unique_id": "1580",
            }
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = next(iter(entry.runtime_data.coordinators.values()))
    subentry = next(iter(entry.subentries.values()))
    entity_registry = er.async_get(hass)
    button_id = entity_registry.async_get_entity_id(
        BUTTON_DOMAIN, DOMAIN, f"{subentry.subentry_id}_refresh"
    )
    assert button_id is not None

    # Simulate a transient coordinator polling failure -> sensor unavailable, button stays available
    mock_fetch.side_effect = TitsaConnectionError("timeout")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    sensor_state = hass.states.get("sensor.nuevo_obrero_1580_next_bus")
    button_state = hass.states.get(button_id)
    assert sensor_state is not None
    assert sensor_state.state == "unavailable"
    assert button_state is not None
    assert button_state.state != "unavailable"

    # Once titsa.com recovers, pressing the refresh button recovers the sensor immediately
    mock_fetch.side_effect = None
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: button_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    sensor_state = hass.states.get("sensor.nuevo_obrero_1580_next_bus")
    assert sensor_state is not None
    assert sensor_state.state != "unavailable"
