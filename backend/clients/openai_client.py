"""Azure OpenAI clients authenticated via Managed Identity.

Two deployments are used throughout the pipeline:
  frontier — GPT-4.1  for Cypher generation (accuracy matters most)
  mini     — GPT-4.1-mini for entity extraction, intent classification, synthesis
"""
from __future__ import annotations
import os
from openai import AsyncAzureOpenAI
from azure.identity.aio import ManagedIdentityCredential, get_bearer_token_provider

_token_provider = None
_frontier: AsyncAzureOpenAI | None = None
_mini: AsyncAzureOpenAI | None = None


def _token_prov():
    global _token_provider
    if _token_provider is None:
        _token_provider = get_bearer_token_provider(
            ManagedIdentityCredential(),
            "https://cognitiveservices.azure.com/.default",
        )
    return _token_provider


def frontier() -> AsyncAzureOpenAI:
    global _frontier
    if _frontier is None:
        _frontier = AsyncAzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            azure_ad_token_provider=_token_prov(),
            api_version="2024-10-21",
        )
    return _frontier


def mini() -> AsyncAzureOpenAI:
    global _mini
    if _mini is None:
        _mini = AsyncAzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            azure_ad_token_provider=_token_prov(),
            api_version="2024-10-21",
        )
    return _mini
