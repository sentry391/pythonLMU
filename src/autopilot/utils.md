# Autopilot Utils - Thread-Safe Helper Functions

## Overview

This module provides **thread-safe utility functions** for the Driver Autopilot system. All functions are designed to handle concurrent access safely and gracefully handle errors.

## Location

```
src/autopilot/utils.py
```

## What's New

All utility functions have been **moved to `utils.py`** from the deprecated `driver_autopilot_fixes.py`.

### Migration Guide

| OLD Import | NEW Import |
|------------|------------|
| `from driver_autopilot_fixes import safe_divide` | `from autopilot.utils import safe_divide` |
| `from driver_autopilot_fixes import ThreadSafeState` | `from autopilot.utils import ThreadSafeState` |
| `from driver_autopilot_fixes import SafeCallbacks` | `from autopilot.utils import SafeCallbacks` |

## Functions

### Data Validation
- **`safe_divide(a, b, default=0.0)`** - Safe division with zero-check
- **`validate_car_data(car)`** - Validate car data before processing
- **`safe_getattr(obj, attr_name, default=None)`** - Safe attribute access

### State Management
- **`ThreadSafeState`** - Thread-safe state management
- **`ThreadSafeStats`** - Thread-safe statistics management

### Callbacks & Events
- **`SafeCallbacks`** - Thread-safe callback management
- **`safe_publish_event(event_bus, event_type, data, source)`** - Safe event publishing
- **`safe_subscribe_event(event_bus, event_type, callback, source)`** - Safe event subscription

### Telemetry
- **`safe_extract_telemetry(telemetry_data, slot_id)`** - Extract telemetry data safely
- **`safe_create_telemetry_snapshot(client, race_data, pinned_car_service)`** - Create telemetry snapshot
- **`calculate_position_score(car, cars, phase)`** - Calculate position score
- **`calculate_proximity_score(car, cars)`** - Calculate proximity score

### Time & Cooldown
- **`calculate_cooldown_status(current_time, last_focused_time, cooldown_seconds)`** - Check cooldown status
- **`get_cooldown_time_remaining(current_time, last_focused_time, cooldown_seconds)`** - Get remaining cooldown time

### Safety Helpers
- **`safe_setattr(obj, attr_name, value)`** - Set attribute safely
- **`safe_getattr_safe(obj, attr_name, default=None)`** - Safe attribute access with exception handling
- **`safe_call_with_fallback(func, fallback=None, *args, **kwargs)`** - Call function with fallback
- **`safe_execute(func, error_handler=None)`** - Execute function with error handling
- **`safe_get_car_by_slot(race_data, slot_id)`** - Get car by slot ID safely
- **`safe_update_focus_car(safe, race_data, slot_id)`** - Update focus car safely
- **`check_replay_active(client, timeout=1.0)`** - Check if replay is active
- **`safe_publish_event(...)`** - Publish event safely
- **`safe_subscribe_event(...)`** - Subscribe to event safely
- **`safe_export_learning_data(decision_history, filepath)`** - Export learning data safely

## Usage Examples

### Thread-Safe Statistics
```python
from autopilot.utils import ThreadSafeStats

stats = ThreadSafeStats()
stats.increment('total_decisions')
stats.set_avg('avg_feedback', 0.85)
avg = stats.get('avg_feedback')
```

### Safe Attribute Access
```python
from autopilot.utils import safe_getattr, safe_setattr

# Get attribute safely
speed = safe_getattr(car, 'speed', 0.0)

# Set attribute safely
safe_setattr(car, 'telemetry_speed', 200.0)
```

### Thread-Safe State
```python
from autopilot.utils import ThreadSafeState

state = ThreadSafeState()
state.set('current_focus', slot_id)
focus = state.get('current_focus', None)
```

### Safe Callbacks
```python
from autopilot.utils import SafeCallbacks

callbacks = SafeCallbacks()
callbacks.register(my_callback)
callbacks.unregister(my_callback)

results = callbacks.call_all(arg1, arg2)
```

## Deprecated File

**`src/autopilot/driver_autopilot_fixes.py`** is now **DEPRECATED** and will be removed in a future version.

All functions have been moved to `utils.py`. This file is kept only for backward compatibility.

---

**Last Updated:** 2025-04-15
