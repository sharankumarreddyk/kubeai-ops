# ADR-007: Multi-AI Engine Support

## Status

Accepted

## Date

2024-02-24

## Context

The AI Incident Agent initially supported only Claude (Anthropic) for root cause analysis. This created several limitations:

1. **Vendor Lock-in**: Organizations committed to other AI providers couldn't adopt the platform
2. **Cost Optimization**: No ability to use cheaper models for simple incidents
3. **Privacy Requirements**: Some organizations require on-premises AI for sensitive data
4. **Availability**: Single provider dependency creates availability risks
5. **Testing**: Using production AI APIs for testing is costly and slow

We needed to support multiple AI backends while maintaining a consistent interface for the rest of the system.

## Decision

Implement a pluggable AI engine architecture supporting multiple backends:

### Supported Engines

| Engine | Provider | Use Case |
|--------|----------|----------|
| Claude | Anthropic | Production (high-quality analysis) |
| OpenAI | OpenAI | Production (alternative) |
| Ollama | Self-hosted | Privacy-sensitive, development |
| Bedrock | AWS | Enterprise AWS environments |
| Mock | Testing | CI/CD, demos |

### Architecture

```python
# Abstract base class
class AIEngine(ABC):
    @abstractmethod
    async def analyze_incident(
        self,
        alert_data: dict,
        metrics_context: dict,
        logs_context: str
    ) -> AnalysisResult:
        pass

# Concrete implementations
class ClaudeEngine(AIEngine): ...
class OpenAIEngine(AIEngine): ...
class OllamaEngine(AIEngine): ...
class BedrockEngine(AIEngine): ...
class MockEngine(AIEngine): ...

# Factory for engine selection
def create_ai_engine(config: AIConfig) -> AIEngine:
    engines = {
        "claude": ClaudeEngine,
        "openai": OpenAIEngine,
        "ollama": OllamaEngine,
        "bedrock": BedrockEngine,
        "mock": MockEngine,
    }
    return engines[config.backend](config)
```

### Configuration

```yaml
ai_engine:
  backend: "claude"  # claude, openai, ollama, bedrock, mock

  claude:
    model: "claude-sonnet-4-20250514"
    api_key: "${ANTHROPIC_API_KEY}"

  openai:
    model: "gpt-4-turbo"
    api_key: "${OPENAI_API_KEY}"

  ollama:
    model: "llama3:8b"
    base_url: "http://localhost:11434"

  bedrock:
    model_id: "anthropic.claude-3-sonnet-20240229-v1:0"
    region: "us-east-1"
```

## Consequences

### Positive

1. **Flexibility**: Organizations can choose their preferred AI provider
2. **Cost Optimization**: Use cheaper models for low-severity incidents
3. **Privacy Compliance**: On-premises option with Ollama
4. **Testing**: Mock engine enables fast, free automated testing
5. **Resilience**: Can fall back to alternative engines on failure
6. **Future-Proof**: Easy to add new AI providers

### Negative

1. **Complexity**: More code to maintain across multiple integrations
2. **Inconsistency**: Different models may produce different analysis quality
3. **Configuration**: More options mean more potential misconfiguration
4. **Testing Burden**: Each engine needs thorough testing

### Neutral

1. **Prompt Engineering**: Same prompts work across engines with minor adjustments
2. **Response Parsing**: Standardized output format handles engine differences

## Alternatives Considered

### Alternative 1: Claude-Only

- **Description**: Keep single Claude integration
- **Pros**: Simpler, consistent quality
- **Cons**: Vendor lock-in, no local/private option
- **Why not chosen**: Too restrictive for enterprise adoption

### Alternative 2: LangChain Abstraction

- **Description**: Use LangChain for multi-provider support
- **Pros**: Rich ecosystem, many providers out-of-box
- **Cons**: Heavy dependency, abstraction overhead
- **Why not chosen**: Adds significant complexity for our focused use case

### Alternative 3: OpenRouter

- **Description**: Use OpenRouter as single API for multiple models
- **Pros**: One integration, many models
- **Cons**: External dependency, no self-hosted option
- **Why not chosen**: Still creates dependency, doesn't solve privacy requirements

## References

- [Anthropic Claude API](https://docs.anthropic.com/claude/reference/getting-started-with-the-api)
- [OpenAI API](https://platform.openai.com/docs/api-reference)
- [Ollama](https://ollama.ai/)
- [AWS Bedrock](https://docs.aws.amazon.com/bedrock/)
- [ADR-003: AI Agent Design](./003-ai-agent-design.md)
