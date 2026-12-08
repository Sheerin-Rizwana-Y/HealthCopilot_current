"""Doctor-authored configuration, not measurement entry or diagnosis."""
from datetime import date
from typing import Literal
from pydantic import Field, field_validator, model_validator
from .schemas import StrictModel

ALIASES = {'bp':'blood_pressure','blood_glucose':'glucose','body_weight':'weight',
    'thyroid_tsh':'tsh','thyroid_t3':'t3','thyroid_t4':'t4'}
STANDARD = {'blood_pressure','glucose','hba1c','tsh','t3','t4','weight'}

class Bounds(StrictModel):
    lower: float | None = Field(default=None, allow_inf_nan=False, strict=True)
    upper: float | None = Field(default=None, allow_inf_nan=False, strict=True)

    @model_validator(mode='after')
    def ordered(self):
        if self.lower is None and self.upper is None:
            raise ValueError('Supply at least one bound')
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise ValueError('Lower must not exceed upper')
        return self

class Component(StrictModel):
    identifier: str = Field(pattern=r'^[a-z][a-z0-9_]{0,63}$')
    name: str = Field(min_length=1,max_length=100)
    unit: str = Field(min_length=1,max_length=32)
    reference_range: Bounds | None = None
    monitoring_thresholds: Bounds | None = None

    @field_validator('name','unit')
    @classmethod
    def text(cls,value):
        value=value.strip()
        if not value or not value.isprintable():
            raise ValueError('Use nonblank printable text')
        return value

class Frequency(StrictModel):
    kind: Literal['daily','weekly','biweekly','monthly','quarterly','custom','as_needed']
    interval: int | None = Field(default=None,ge=1,le=10000,strict=True)
    interval_unit: Literal['hours','days','weeks','months'] | None = None

    @model_validator(mode='after')
    def interval_pair(self):
        if self.kind == 'custom':
            if self.interval is None or self.interval_unit is None:
                raise ValueError('Custom frequency requires interval and interval_unit')
        elif self.interval is not None or self.interval_unit is not None:
            raise ValueError('Intervals are only supplied for custom frequency')
        return self

class Configuration(StrictModel):
    parameter_name: str = Field(min_length=1,max_length=100)
    monitoring_reason: str = Field(min_length=1,max_length=1000)
    category: Literal['continuous_sensor','periodic_measurement']
    source: Literal['manual','device','laboratory']
    measurement_type: Literal['numeric'] = 'numeric'
    structure: Literal['single','multi']
    components: list[Component] = Field(min_length=1,max_length=16)
    frequency: Frequency
    clinical_instructions: str = Field(default='',max_length=2000)
    effective_date: date

    @field_validator('parameter_name','monitoring_reason')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():
            raise ValueError('Must not be blank')
        return value.strip()

    @field_validator('effective_date')
    @classmethod
    def effective(cls,value):
        if value.year < 1900:
            raise ValueError('Effective date must be from 1900 onward')
        return value

    @model_validator(mode='after')
    def consistent(self):
        ids=[c.identifier for c in self.components]
        if len(ids)!=len(set(ids)):
            raise ValueError('Component identifiers must be unique')
        if (self.structure=='single' and len(ids)!=1) or (self.structure=='multi' and len(ids)<2):
            raise ValueError('Structure must match component count')
        if self.category=='continuous_sensor' and self.source!='device':
            raise ValueError('Continuous sensors require device source')
        return self

class MonitoringCreate(StrictModel):
    parameter_id: str = Field(min_length=1,max_length=64)
    context: str = Field(default='default',min_length=1,max_length=64)
    configuration: Configuration
    status: Literal['active','inactive'] = 'active'

    @field_validator('parameter_id','context')
    @classmethod
    def identifier(cls,value,info):
        import re
        value=value.strip().lower().replace('-','_')
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}',value):
            raise ValueError('Use a lowercase identifier')
        return ALIASES.get(value,value) if info.field_name=='parameter_id' else value

class MonitoringUpdate(StrictModel):
    expected_version: int = Field(ge=1,strict=True)
    configuration: Configuration

class MonitoringStatus(StrictModel):
    expected_version: int = Field(ge=1,strict=True)

def validate_parameter(parameter,context,config):
    from fastapi import HTTPException
    if parameter not in STANDARD and not parameter.startswith('custom_'):
        raise HTTPException(422,'Custom parameter identifiers must begin custom_')
    if parameter=='glucose' and context not in {'fasting','random','post_meal'}:
        raise HTTPException(422,'Glucose context must be fasting, random or post_meal')
    ids={c.identifier for c in config.components}
    if parameter=='blood_pressure':
        if ids!={'systolic','diastolic'} or len({c.unit for c in config.components})!=1:
            raise HTTPException(422,'Blood pressure requires systolic/diastolic with matching units')
    elif parameter in STANDARD and config.structure!='single':
        raise HTTPException(422,'This standard parameter requires a single value')
