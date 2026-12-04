"""采集器模块：每个平台一个采集器，统一继承 BaseCollector。"""
from .base import BaseCollector
from .registry import CollectorRegistry

__all__ = ["BaseCollector", "CollectorRegistry"]
