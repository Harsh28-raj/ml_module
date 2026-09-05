from typing import Dict, Any

class VehicleRegistryProvider:
    async def lookup_vehicle(self, plate_number: str) -> Dict[str, Any]:
        raise NotImplementedError

class MockVehicleRegistryProvider(VehicleRegistryProvider):
    async def lookup_vehicle(self, plate_number: str) -> Dict[str, Any]:
        # Mock VAHAN API response
        return {
            "plate_number": plate_number,
            "vehicle_type": "car",
            "fuel_type": "petrol",
            "registration_state": plate_number[:2] if len(plate_number) > 2 else "Unknown",
            "registration_date": "2024-01-10",
            "owner_name": "***HIDDEN***" # Do not expose PII
        }

registry_provider = MockVehicleRegistryProvider()
