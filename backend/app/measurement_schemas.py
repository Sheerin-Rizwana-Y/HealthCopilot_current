from datetime import datetime,timezone
from pydantic import Field,field_validator
from typing import Literal
from .schemas import StrictModel

class MeasuredValue(StrictModel):
    value:float=Field(strict=True,allow_inf_nan=False)
    unit:str=Field(min_length=1,max_length=32)

class PeriodicMeasurementCreate(StrictModel):
    configuration_id:str=Field(pattern=r'^[a-f0-9]{64}$')
    configuration_version:int=Field(ge=1,strict=True)
    values:dict[str,MeasuredValue]=Field(min_length=1,max_length=16)
    measured_at:datetime
    source:Literal['manual','laboratory','device']
    notes:str=Field(default='',max_length=2000)

    @field_validator('measured_at',mode='before')
    @classmethod
    def timestamp_input(cls,value):
        if not isinstance(value,(str,datetime)):
            raise ValueError('Use a timezone-aware ISO date-time')
        return value

    @field_validator('measured_at')
    @classmethod
    def aware(cls,value):
        if value.tzinfo is None or value.year<1900:
            raise ValueError('Use a timezone-aware date-time from 1900 onward')
        return value.astimezone(timezone.utc)
