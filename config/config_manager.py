"""
配置管理器模块
统一管理Pipeline配置
"""
import os
import copy
import re
import yaml
from typing import Dict, Any, Optional, List, Tuple
from dotenv import load_dotenv

from utils.file_utils import atomic_write_text

load_dotenv()


class ConfigManager:
    """配置管理器"""

    PROVIDER_DEFAULTS = {
        'opencode': {
            'name': 'kimi-k2.6',
            'base_url': 'https://opencode.ai/zen/go/v1',
        },
        'dashscope': {'name': 'qwen-long', 'base_url': ''},
        'openai_compatible': {'name': '', 'base_url': ''},
    }
    KG_LLM_PROVIDER_DEFAULTS = {
        'opencode': {
            'name': 'kimi-k2.6',
            'base_url': 'https://opencode.ai/zen/go/v1',
        },
        'dashscope': {
            'name': 'qwen-plus',
            'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        },
        'openai_compatible': {'name': '', 'base_url': ''},
    }
    KG_EMBEDDING_PROVIDER_DEFAULTS = {
        'dashscope': {
            'name': 'text-embedding-v3',
            'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        },
        # 其他提供商的 embedding 模型能力不作猜测，必须显式配置。
        'opencode': {'name': '', 'base_url': 'https://opencode.ai/zen/go/v1'},
        'openai_compatible': {'name': '', 'base_url': ''},
    }
    
    DEFAULT_CONFIG = {
        'model': {
            'provider': 'opencode',
            'name': 'kimi-k2.6',
            'api_key': '',  # 从环境变量或配置文件读取
            'base_url': 'https://opencode.ai/zen/go/v1',
            'temperature': 0.7,
            'max_tokens': 8192,  # kimi-k2.6 推理模型需更大 token 空间
            'context_window': 131072,
            'input_cost_per_million': None,
            'output_cost_per_million': None,
            'top_p': 1.0,
        },
        'prompt': {
            'version': 'v3.0',
        },
        'pipeline': {
            'skip_existing': True,
            'verbose': True,
            'parallel': False,
            'max_workers': 3
        },
        'output': {
            'base_dir': 'output',
            'raw_texts_dir': 'raw_texts',
            'notes_dir': 'notes',
            'backup_enabled': True
        },
        'knowledge_graph': {
            'llm': {
                'provider': 'dashscope',
                'name': 'qwen-plus',
                'api_key': '',
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
            },
            'embedding': {
                'provider': 'dashscope',
                'name': 'text-embedding-v3',
                'api_key': '',
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'dimension': 1024,
            },
        }
    }
    
    def __init__(self, config_path: Optional[str] = None):
        """
        初始化配置管理器
        
        Args:
            config_path: 配置文件路径
        """
        self.config_path = config_path or "config.yaml"
        self.config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        config = copy.deepcopy(self.DEFAULT_CONFIG)
        file_config = {}

        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    file_config = yaml.safe_load(f) or {}
                config = self._merge_config(config, file_config)
            except Exception as exc:
                mark = getattr(exc, 'problem_mark', None)
                location = (
                    f"（第{mark.line + 1}行，第{mark.column + 1}列）"
                    if mark else ''
                )
                print(
                    f"⚠️  加载配置文件失败: {type(exc).__name__}{location}，使用默认配置"
                )
        else:
            print("ℹ️  未找到 config.yaml，请复制 config.yaml.example 并编辑")
            print("   或按 model.provider 设置对应的 OPENCODE_API_KEY / DASHSCOPE_API_KEY / API_KEY")

        model_config = config['model']
        file_model_config = file_config.get('model', {})
        if 'provider' not in file_model_config and file_model_config:
            model_config['provider'] = self._infer_provider(
                model_config.get('base_url', ''), model_config.get('name', '')
            )
        else:
            model_config['provider'] = self._normalize_provider(
                model_config.get('provider')
            )
            provider_defaults = self.PROVIDER_DEFAULTS.get(
                model_config['provider'], {}
            )
            for field in ('name', 'base_url'):
                if field not in file_model_config:
                    model_config[field] = provider_defaults.get(field, '')
        self._configured_api_key = model_config.get('api_key', '')
        self._configured_provider = model_config.get('provider')
        self._apply_provider_credentials(config)

        file_kg_config = file_config.get('knowledge_graph', {})
        kg_config = config.setdefault('knowledge_graph', {})
        # 兼容旧 embedding_model 命名，但运行时只暴露明确的 embedding 路由。
        if 'embedding' not in file_kg_config and 'embedding_model' in file_kg_config:
            legacy_embedding = file_kg_config.get('embedding_model') or {}
            kg_config['embedding'] = self._merge_config(
                copy.deepcopy(self.DEFAULT_CONFIG['knowledge_graph']['embedding']),
                legacy_embedding,
            )
            if 'model' in legacy_embedding and 'name' not in legacy_embedding:
                kg_config['embedding']['name'] = legacy_embedding['model']
        kg_config.pop('embedding_model', None)

        for route_name in ('llm', 'embedding'):
            route = kg_config.setdefault(
                route_name,
                copy.deepcopy(self.DEFAULT_CONFIG['knowledge_graph'][route_name]),
            )
            route['provider'] = self._normalize_provider(route.get('provider'))
            default_map = (
                self.KG_LLM_PROVIDER_DEFAULTS
                if route_name == 'llm' else self.KG_EMBEDDING_PROVIDER_DEFAULTS
            )
            defaults = default_map.get(route.get('provider'), {})
            file_route = file_kg_config.get(route_name, {})
            if route_name == 'embedding' and not file_route:
                file_route = file_kg_config.get('embedding_model', {})
            if 'name' not in file_route and 'model' not in file_route:
                route['name'] = defaults.get('name', route.get('name', ''))
            if 'base_url' not in file_route:
                route['base_url'] = defaults.get('base_url', route.get('base_url', ''))

        self._configured_kg_routes = {
            name: {
                'provider': kg_config[name].get('provider'),
                'api_key': kg_config[name].get('api_key', ''),
            }
            for name in ('llm', 'embedding')
        }
        self._apply_kg_credentials(config)

        return config

    @staticmethod
    def _infer_provider(base_url: str, model_name: str = '') -> str:
        endpoint = (base_url or '').lower()
        if not endpoint or 'dashscope' in endpoint:
            return 'dashscope'
        if 'opencode' in endpoint:
            return 'opencode'
        return 'openai_compatible'

    @staticmethod
    def _normalize_provider(provider: str) -> str:
        return {'openai': 'openai_compatible'}.get(provider, provider)

    def _apply_provider_credentials(self, config: Dict[str, Any]) -> None:
        model_config = config['model']
        provider = self._normalize_provider(model_config.get('provider')) or self._infer_provider(
            model_config.get('base_url', ''), model_config.get('name', '')
        )
        model_config['provider'] = provider
        env_name = {
            'opencode': 'OPENCODE_API_KEY',
            'dashscope': 'DASHSCOPE_API_KEY',
            'openai_compatible': 'API_KEY',
        }.get(provider)
        configured_key = ''
        if provider == getattr(self, '_configured_provider', provider):
            configured_key = getattr(
                self, '_configured_api_key', model_config.get('api_key', '')
            )
        model_config['api_key'] = (
            os.environ.get(env_name, '') if env_name else ''
        ) or configured_key

    @staticmethod
    def _provider_env_name(provider: str) -> Optional[str]:
        return {
            'opencode': 'OPENCODE_API_KEY',
            'dashscope': 'DASHSCOPE_API_KEY',
            'openai_compatible': 'API_KEY',
        }.get(provider)

    def _apply_kg_credentials(self, config: Dict[str, Any]) -> None:
        kg_config = config.setdefault('knowledge_graph', {})
        purpose_env = {
            'llm': 'KG_LLM_API_KEY',
            'embedding': 'KG_EMBEDDING_API_KEY',
        }
        for route_name in ('llm', 'embedding'):
            route = kg_config.get(route_name, {})
            provider = self._normalize_provider(route.get('provider'))
            route['provider'] = provider
            configured = getattr(self, '_configured_kg_routes', {}).get(
                route_name, {}
            )
            configured_key = (
                configured.get('api_key', '')
                if provider == configured.get('provider') else ''
            )
            route['api_key'] = (
                os.environ.get(purpose_env[route_name], '')
                or configured_key
            )

    def apply_model_overrides(
        self, model: str = None, endpoint: str = None, provider: str = None
    ) -> None:
        """应用 CLI 模型覆盖，并按最终 provider 重新绑定凭据。"""
        model_config = self.config['model']
        previous_provider = model_config.get('provider')
        if model is not None:
            model_config['name'] = model
        if endpoint is not None:
            model_config['base_url'] = endpoint
        if provider is not None:
            provider = self._normalize_provider(provider)
            model_config['provider'] = provider
            if endpoint is None and provider != previous_provider:
                provider_defaults = self.PROVIDER_DEFAULTS.get(provider, {})
                model_config['base_url'] = provider_defaults.get('base_url', '')
                if model is None:
                    model_config['name'] = provider_defaults.get('name', '')
        elif endpoint is not None:
            model_config['provider'] = self._infer_provider(
                endpoint, model_config.get('name', '')
            )
        self._apply_provider_credentials(self.config)

    def apply_kg_llm_overrides(
        self, model: str = None, endpoint: str = None, provider: str = None
    ) -> None:
        """只覆盖实验知识库的 LLM 路由，不改变 Embedding 路由。"""
        route = self.config['knowledge_graph']['llm']
        previous_provider = route.get('provider')
        if model is not None:
            route['name'] = model
        if endpoint is not None:
            route['base_url'] = endpoint
        if provider is not None:
            provider = self._normalize_provider(provider)
            route['provider'] = provider
            if endpoint is None and provider != previous_provider:
                defaults = self.KG_LLM_PROVIDER_DEFAULTS.get(provider, {})
                route['base_url'] = defaults.get('base_url', '')
                if model is None:
                    route['name'] = defaults.get('name', '')
        elif endpoint is not None:
            route['provider'] = self._infer_provider(
                endpoint, route.get('name', '')
            )
        self._apply_kg_credentials(self.config)

    def get_knowledge_graph_runtime(self) -> Dict[str, Any]:
        """返回不与核心 model 路由混用的知识库运行配置。"""
        kg = self.config.get('knowledge_graph', {})
        return copy.deepcopy({
            'llm': kg.get('llm', {}),
            'embedding': kg.get('embedding', {}),
        })

    def validate_knowledge_graph(self) -> Tuple[bool, List[str]]:
        """验证知识库 LLM 与 Embedding 两条独立路由。"""
        errors = []
        runtime = self.get_knowledge_graph_runtime()
        for route_name in ('llm', 'embedding'):
            route = runtime.get(route_name, {})
            prefix = f'knowledge_graph.{route_name}'
            provider = route.get('provider')
            if provider not in {'opencode', 'dashscope', 'openai_compatible'}:
                errors.append(f"不支持的提供商({prefix}.provider): {provider}")
            if not route.get('name'):
                errors.append(f"缺少模型名称({prefix}.name)")
            if not route.get('base_url'):
                errors.append(f"缺少 API 端点({prefix}.base_url)")
            if not route.get('api_key'):
                errors.append(f"缺少 API 密钥({prefix}.api_key)")
        dimension = runtime.get('embedding', {}).get('dimension')
        if not isinstance(dimension, int) or dimension <= 0:
            errors.append("knowledge_graph.embedding.dimension 必须为正整数")
        return len(errors) == 0, errors
    
    def _merge_config(self, base: Dict, override: Dict) -> Dict:
        """合并配置字典"""
        result = base.copy()
        
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_config(result[key], value)
            else:
                result[key] = value
        
        return result
    
    def get(self, key: str, default=None) -> Any:
        """
        获取配置项
        
        Args:
            key: 配置键(支持点号分隔的路径,如'model.name')
            default: 默认值
            
        Returns:
            配置值
        """
        keys = key.split('.')
        value = self.config
        
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default
        
        return value if value is not None else default
    
    def set(self, key: str, value: Any):
        """
        设置配置项
        
        Args:
            key: 配置键(支持点号分隔的路径)
            value: 配置值
        """
        keys = key.split('.')
        config = self.config
        
        # 导航到最后一层
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        
        # 设置值
        config[keys[-1]] = value
    
    def save(self, path: Optional[str] = None):
        """
        保存配置到文件
        
        Args:
            path: 保存路径(默认使用初始化时的路径)
        """
        save_path = path or self.config_path
        
        try:
            safe_config = self._redact_secrets(self.config, replacement='')
            atomic_write_text(
                save_path,
                yaml.dump(
                    safe_config, allow_unicode=True, default_flow_style=False
                ),
            )
            return True
        except Exception as e:
            print(f"❌ 保存配置失败: {e}")
            return False
    
    def get_model_config(self) -> Dict[str, Any]:
        """获取模型配置"""
        return self.config.get('model', {})
    
    def get_prompt_config(self) -> Dict[str, Any]:
        """获取提示词配置"""
        return self.config.get('prompt', {})
    
    def get_pipeline_config(self) -> Dict[str, Any]:
        """获取Pipeline配置"""
        return self.config.get('pipeline', {})
    
    def get_output_config(self) -> Dict[str, Any]:
        """获取输出配置"""
        return self.config.get('output', {})
    
    def validate(self) -> Tuple[bool, List[str]]:
        """
        验证配置完整性
        
        Returns:
            (是否有效, 错误信息列表)
        """
        errors = []
        
        # 检查必需配置
        if not self.get('model.api_key'):
            errors.append("缺少API密钥(model.api_key或环境变量 OPENCODE_API_KEY / DASHSCOPE_API_KEY)")
        
        if not self.get('model.name'):
            errors.append("缺少模型名称(model.name)")

        provider = self.get('model.provider')
        if provider not in {'opencode', 'dashscope', 'openai_compatible'}:
            errors.append(f"不支持的模型提供商(model.provider): {provider}")

        if provider != 'dashscope' and not self.get('model.base_url'):
            errors.append(f"提供商 {provider} 缺少 model.base_url")

        max_tokens = self.get('model.max_tokens')
        context_window = self.get('model.context_window')
        if not isinstance(max_tokens, int) or max_tokens <= 0:
            errors.append("model.max_tokens 必须为正整数")
        if (
            not isinstance(context_window, int)
            or context_window <= 0
            or (isinstance(max_tokens, int) and context_window <= max_tokens)
        ):
            errors.append("model.context_window 必须为大于 max_tokens 的正整数")
        for rate_name in ('input_cost_per_million', 'output_cost_per_million'):
            rate = self.get(f'model.{rate_name}')
            if rate is not None and (
                not isinstance(rate, (int, float)) or rate < 0
            ):
                errors.append(f"model.{rate_name} 必须为非负数或 null")
        
        if not self.get('prompt.version'):
            errors.append("缺少提示词版本(prompt.version)")
        
        return (len(errors) == 0, errors)
    
    def display(self):
        """显示当前配置"""
        display_config = self._redact_secrets(self.config, replacement='***')

        print("\n当前配置:")
        print("="*60)
        print(yaml.dump(display_config, allow_unicode=True, default_flow_style=False))
        print("="*60)

    @classmethod
    def _redact_secrets(cls, value: Any, replacement: str) -> Any:
        if isinstance(value, dict):
            redacted = {}
            for key, item in value.items():
                normalized = re.sub(r'[^a-z0-9]', '', str(key).lower())
                is_secret = (
                    normalized in {
                        'apikey', 'password', 'authorization', 'credential',
                        'credentials', 'privatekey', 'clientkey', 'bearer',
                        'cookie',
                    }
                    or 'token' in normalized
                    or 'secret' in normalized
                )
                redacted[key] = (
                    replacement if is_secret and item else
                    cls._redact_secrets(item, replacement)
                )
            return redacted
        if isinstance(value, list):
            return [cls._redact_secrets(item, replacement) for item in value]
        return copy.deepcopy(value)
