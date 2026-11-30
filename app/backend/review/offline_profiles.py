"""Immutable, file-only experimental profiles; never a business DB registry."""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

APPROVED_HASH = '2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0'
PROFILE_PATH = Path(__file__).with_name('fsrs_profile_v1.json')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class Profile:
    _json: str

    @classmethod
    def approved(cls):
        profile = cls.create(json.loads(PROFILE_PATH.read_text(encoding='utf-8')))
        if profile.config_hash != APPROVED_HASH:
            raise ValueError('Frozen profile hash mismatch')
        return profile

    @classmethod
    def create(cls, config):
        baseline = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
        if digest(baseline) != APPROVED_HASH:
            raise ValueError('Frozen profile modified')
        if type(config) is not dict or set(config) != set(baseline):
            raise ValueError('Unknown profile schema')
        # Only these numerical variations are understood by adapter version 1.
        variable = {'parameters', 'desired_retention', 'maximum_interval_days'}
        if any(canonical(config[k]) != canonical(baseline[k]) for k in baseline if k not in variable):
            raise ValueError('Unsupported implementation/time/event/runtime policy')
        weights = config['parameters']
        if type(weights) is not list or len(weights) != 21 or any(type(w) not in (float,int) or not math.isfinite(w) for w in weights):
            raise ValueError('Invalid parameters')
        retention = config['desired_retention']
        if type(retention) not in (float,int) or not 0 < retention < 1:
            raise ValueError('Invalid retention')
        maximum = config['maximum_interval_days']
        if type(maximum) is not int or not 1 <= maximum <= 36500:
            raise ValueError('Invalid maximum interval')
        return cls(canonical(config))

    @property
    def config(self):
        return json.loads(self._json)

    @property
    def config_hash(self):
        return hashlib.sha256(self._json.encode('utf-8')).hexdigest()

    @property
    def id(self):
        rate = round(self.config['desired_retention'] * 100)
        return f'fsrs6-py633-sg-day-r{rate:03}-v1-{self.config_hash[:12]}'


class ProfileRegistry:
    def __init__(self, profiles=()):
        self._profiles = {}
        for profile in profiles:
            self.add(profile)

    def add(self, profile):
        prior = self._profiles.get(profile.id)
        if prior and prior != profile:
            raise ValueError('Profile identity conflict')
        self._profiles[profile.id] = profile

    def get(self, identity):
        if identity not in self._profiles:
            raise ValueError('Unknown offline profile')
        return self._profiles[identity]
