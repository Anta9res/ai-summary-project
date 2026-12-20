"""
统一后处理模块
整合格式修复和质量检测功能
自动检测并修复常见问题,生成质量报告
"""
import re
from typing import Tuple, List, Dict


class PostProcessor:
    """后处理器类 - 格式修复 + 质量检测"""
    
    def __init__(self):
        """初始化后处理器"""
        self.quality_issues = []
    
    def process(self, content: str, file_path: str) -> Tuple[str, bool]:
        """
        处理生成的内容
        
        Args:
            content: 原始内容
            file_path: 文件路径(用于日志)
            
        Returns:
            (处理后的内容, 质量检测通过标志)
        """
        # 步骤1: 格式修复
        content = self.fix_markdown_format(content)
        content = self.remove_code_block_wrapper(content)
        content = self.clean_trailing_markers(content)
        content = self.fix_latex_format(content)  # 🆕 LaTeX格式修复
        content, downgraded_claims = self.downgrade_unsupported_exam_claims(
            content
        )
        
        # 步骤2: 质量检测
        issues = self.quality_check(content, file_path)
        latex_issues = self.check_latex_format(content, file_path)  # 🆕 LaTeX格式检测
        issues.extend(latex_issues)
        if downgraded_claims:
            issues.append({
                'file': file_path,
                'issue': (
                    f'发现并降级{downgraded_claims}行缺少考试证据类型或可追溯定位的'
                    '确定性考试表述'
                ),
                'severity': 'warning'
            })
        
        # 步骤3: 记录问题
        if issues:
            self.quality_issues.extend(issues)
        quality_passed = not any(issue['severity'] == 'error' for issue in issues)
        
        # 步骤4: 添加质量标记(如果通过)
        if quality_passed:
            content = self.add_quality_marker(content)
        
        return content, quality_passed

    def downgrade_unsupported_exam_claims(
        self, content: str
    ) -> Tuple[str, int]:
        """降级没有同行可追溯来源的必考、常考和真题断言。"""
        claim_pattern = re.compile(
            r'核心必考|必考|常考点|常考|历年真题方向|高频考点|考试重点|'
            r'(?:考试)?一定会出现|必然(?:会)?考|必然出现'
        )
        evidence_type_pattern = re.compile(
            r'教师明确(?:标注|说明|提示)|教学大纲|历年真题|\d{4}年真题'
        )
        evidence_location_pattern = re.compile(
            r'课件\s*第?\s*\d+\s*页|'
            r'第\s*[一二三四五六七八九十\d]+\s*章|'
            r'(?:\d{4}年)?真题\s*第?\s*\d+\s*题|'
            r'大纲\s*第?\s*[一二三四五六七八九十\d]+'
        )
        negative_evidence_pattern = re.compile(
            r'未提供|没有(?:相关)?|无(?:相关)?(?:真题|大纲|教师提示|证据)|缺少'
        )
        replacements = (
            ('考试一定会出现', '题型推测可能涉及'),
            ('一定会出现', '可能涉及'),
            ('必然会考', '可能考查'),
            ('必然考', '可能考查'),
            ('必然出现', '可能涉及'),
            ('核心必考', '课件核心'),
            ('历年真题方向', '题型推测'),
            ('高频考点', '可能考点'),
            ('考试重点', '课件重点'),
            ('常考点', '可能考点'),
            ('常考', '可能考查'),
            ('必考', '可能考点'),
        )
        fixed_lines = []
        changed = 0
        for line in content.splitlines(keepends=True):
            has_traceable_exam_evidence = (
                bool(re.search(r'(?:证据|来源)\s*[:：]', line))
                and bool(evidence_type_pattern.search(line))
                and bool(evidence_location_pattern.search(line))
                and not bool(negative_evidence_pattern.search(line))
            )
            if claim_pattern.search(line) and not has_traceable_exam_evidence:
                for old, new in replacements:
                    line = line.replace(old, new)
                changed += 1
            fixed_lines.append(line)
        return ''.join(fixed_lines), changed
    
    def fix_markdown_format(self, content: str) -> str:
        """
        修复基本Markdown格式问题
        
        Args:
            content: 原始内容
            
        Returns:
            修复后的内容
        """
        # 修复连续空行(超过2个连续空行合并为2个)
        content = re.sub(r'\n{3,}', '\n\n', content)
        
        # 修复标题前后空行
        lines = content.split('\n')
        fixed_lines = []
        
        for i, line in enumerate(lines):
            # 检测标题行
            if line.strip().startswith('#'):
                # 确保标题前有空行(除非是第一行)
                if i > 0 and fixed_lines and fixed_lines[-1].strip() != '':
                    fixed_lines.append('')
                fixed_lines.append(line)
                # 确保标题后有空行(除非是最后一行)
                if i < len(lines) - 1 and lines[i+1].strip() != '':
                    fixed_lines.append('')
            else:
                fixed_lines.append(line)
        
        return '\n'.join(fixed_lines)
    
    def remove_code_block_wrapper(self, content: str) -> str:
        """
        移除错误的```markdown代码块包裹
        
        Args:
            content: 原始内容
            
        Returns:
            修复后的内容
        """
        lines = content.split('\n')
        
        # 查找```markdown开始标记
        markdown_start_idx = -1
        for i, line in enumerate(lines):
            if line.strip() == '```markdown':
                markdown_start_idx = i
                break
        
        # 如果找到开始标记,从后往前找结束标记```
        markdown_end_idx = -1
        if markdown_start_idx != -1:
            for i in range(len(lines) - 1, markdown_start_idx, -1):
                if lines[i].strip() == '```':
                    markdown_end_idx = i
                    break
        
        # 如果找到完整包裹,移除
        if markdown_start_idx != -1 and markdown_end_idx != -1:
            fixed_lines = []
            fixed_lines.extend(lines[:markdown_start_idx])
            fixed_lines.extend(lines[markdown_start_idx+1:markdown_end_idx])
            if markdown_end_idx + 1 < len(lines):
                fixed_lines.extend(lines[markdown_end_idx+1:])
            return '\n'.join(fixed_lines)

        # 如果仅开标签存在（max_tokens 截断导致无闭合标签），移除开标签行
        if markdown_start_idx != -1:
            lines.pop(markdown_start_idx)
            return '\n'.join(lines)

        return content
    
    def clean_trailing_markers(self, content: str) -> str:
        """
        清理孤立的尾部标记
        
        Args:
            content: 原始内容
            
        Returns:
            清理后的内容
        """
        lines = content.split('\n')
        
        # 清理末尾孤立的```
        while len(lines) > 0 and lines[-1].strip() == '```':
            lines = lines[:-1]
        
        # 清理末尾多余空行
        while len(lines) > 0 and lines[-1].strip() == '':
            lines = lines[:-1]
        
        return '\n'.join(lines)
    
    def quality_check(self, content: str, file_path: str) -> List[Dict]:
        """
        质量检测
        
        Args:
            content: 内容
            file_path: 文件路径
            
        Returns:
            问题列表 [{file, issue, severity}, ...]
        """
        issues = []
        
        # 检测1: 基本结构完整性
        if not re.search(r'### ⭐⭐⭐', content):
            issues.append({
                'file': file_path,
                'issue': '缺少核心知识点标记(⭐⭐⭐)',
                'severity': 'warning'
            })
        
        # 检测2: 最小长度要求
        if len(content) < 500:
            issues.append({
                'file': file_path,
                'issue': '内容过短(<500字符),可能不完整',
                'severity': 'warning'
            })
        
        # 检测3: 必须包含真实标题和非空正文，不能仅凭 "##" 字符串放行
        heading_pattern = r'(?m)^#{2,3}(?!#)\s+\S.*$'
        has_heading = bool(re.search(heading_pattern, content))
        body = re.sub(r'\A---\s*\n.*?\n---\s*\n?', '', content, flags=re.DOTALL)
        body = re.sub(r'<!--.*?-->', '', body, flags=re.DOTALL)
        body = re.sub(r'(?m)^#{1,6}\s*.*$', '', body)
        body = re.sub(r'(?m)^\s*[-*_]{3,}\s*$', '', body)
        has_body = bool(re.search(r'[A-Za-z0-9\u4e00-\u9fff]', body))

        if not has_heading:
            issues.append({
                'file': file_path,
                'issue': '缺少章节标题(##)',
                'severity': 'error'
            })
        elif not has_body:
            issues.append({
                'file': file_path,
                'issue': '章节标题后缺少可用正文内容',
                'severity': 'error'
            })
        
        # 检测4: 代码块残留
        if '```markdown' in content:
            issues.append({
                'file': file_path,
                'issue': '存在代码块包裹问题',
                'severity': 'warning'
            })
        
        # 检测5: 重复段落检测(简单版)
        lines = content.split('\n')
        seen_lines = set()
        duplicate_count = 0
        
        for line in lines:
            stripped = line.strip()
            if len(stripped) > 20:  # 只检测长行
                if stripped in seen_lines:
                    duplicate_count += 1
                else:
                    seen_lines.add(stripped)
        
        if duplicate_count > 3:
            issues.append({
                'file': file_path,
                'issue': f'存在{duplicate_count}处重复内容',
                'severity': 'warning'
            })
        
        # 检测6: 必要标注
        required_markers = ['💡', '🔗']
        for marker in required_markers:
            if marker not in content:
                issues.append({
                    'file': file_path,
                    'issue': f'缺少必要标注: {marker}',
                    'severity': 'warning'
                })
        
        return issues
    
    def add_quality_marker(self, content: str) -> str:
        """
        添加质量通过标记
        
        Args:
            content: 内容
            
        Returns:
            添加标记后的内容
        """
        # 在文档开头添加HTML注释标记
        marker = "<!-- FORMAT_CHECK_PASSED -->\n"
        
        # 检查是否已有标记
        if "FORMAT_CHECK_PASSED" in content:
            return content
        
        # 在元数据头部后添加标记
        lines = content.split('\n')
        
        # 找到元数据结束位置(通常是第一个---)
        insert_idx = 0
        for i, line in enumerate(lines):
            if line.strip() == '---':
                insert_idx = i + 1
                break
        
        # 插入标记
        lines.insert(insert_idx, marker)
        return '\n'.join(lines)
    
    def get_quality_report(self) -> str:
        """
        生成质量报告
        
        Returns:
            格式化的质量报告
        """
        if not self.quality_issues:
            return "\n✅ 质量检测: 所有文件通过检测\n"
        
        # 统计问题
        error_count = len([i for i in self.quality_issues if i['severity'] == 'error'])
        warning_count = len([i for i in self.quality_issues if i['severity'] == 'warning'])
        
        report = f"""
{'='*60}
质量检测报告
{'='*60}
总问题数: {len(self.quality_issues)}
严重问题: {error_count} ❌
警告问题: {warning_count} ⚠️

问题详情:
"""
        
        for issue in self.quality_issues:
            severity_icon = '❌' if issue['severity'] == 'error' else '⚠️'
            report += f"{severity_icon} {issue['file']}\n"
            report += f"   {issue['issue']}\n"
        
        return report
    
    def reset_issues(self):
        """重置问题列表"""
        self.quality_issues = []
    
    def fix_latex_format(self, content: str) -> str:
        """
        自动修复LaTeX公式格式问题
        
        Args:
            content: 原始内容
            
        Returns:
            修复后的内容
        """
        # 修复1: 移除 $$ 后的多余空格
        content = re.sub(r'\$\$\s+\n', '$$\n', content)

        # 修复1b: 移除 $$ 后空行（仅行首 $$ — 开标签特征，避免误触闭标签）
        # $$ 后紧跟空行使 MathJax/KaTeX 将公式块解释为空，后续内容按普通文本处理
        content = re.sub(r'^\$\$\n\n+', '$$\n', content, flags=re.MULTILINE)

        # 修复1c: 移除 $$ 前空格（前置空格 → 部分渲染器无法识别）
        content = re.sub(r'[ \t]+\$\$', '$$', content)

        # 修复2: 移除公式块内的Markdown引用符号 "> "
        # 匹配 $$\n> 开头的行，移除所有 "> "前缀
        content = re.sub(r'\$\$\n((?:>\s+[^\n]+\n)+)>\s+\$\$',
                         lambda m: '$$\n' + re.sub(r'^>\s+', '', m.group(1), flags=re.MULTILINE) + '$$',
                         content)

        # 修复3: 确保公式块后有空行（匹配emoji）
        content = re.sub(
            r'[ \t]*\$\$\n(📌|📊|✏️|📝|✅|📄|🔄)',
            r'$$\n\n\1',
            content
        )

        # 修复4: 含 \begin{...} 的内联 $$...$$ → 标准显示公式 $$\n...\n$$
        # 部分渲染器对 $$CONTENT$$ 单行格式（尤其含矩阵/对齐环境）解析失败
        # 仅匹配单行（无 DOTALL），避免跨 $$ 边界误匹配
        def _expand_to_display(m: re.Match) -> str:
            inner = m.group(1)
            inner = inner.strip()
            return f'$$\n{inner}\n$$'

        content = re.sub(
            r'\$\$\s*(.+?\\begin\{[^}]+\}.+?\\end\{[^}]+\})\s*\$\$',
            _expand_to_display,
            content
        )

        # 修复5: \begin{...}^ 和 \\^ → 在 ^/_ 前插入 {}
        # 根因：^ 紧贴 \begin 或 \\ 时，KaTeX 将上标附着到命令本身，
        # 产生 "Got group of unknown type: 'internal'" 错误
        def _fix_katex_script_attachment(m: re.Match) -> str:
            inner = m.group(1)
            # \begin{xxx}^ → \begin{xxx}{}^, \begin{xxx}_ → \begin{xxx}{}_
            inner = re.sub(r'(\\begin\{[^}]+\})([\^_])', r'\1{}\2', inner)
            # \\^ → \\{}^, \\_ → \\{}_
            inner = inner.replace(r'\\^', r'\\{}^')
            inner = inner.replace(r'\\_', r'\\{}_')
            # \;^, \,^, \:^, \!^ → 插入 {}（间距命令无法承载上标/下标）
            inner = re.sub(r'(\\[;,:\!])([\^_])', r'\1{}\2', inner)
            return f'$$\n{inner}\n$$'

        content = re.sub(
            r'\$\$\n(.+?)\n\$\$',
            _fix_katex_script_attachment,
            content
        )

        # 修复6: 内联公式中间距命令后 ^/_ 插入 {}
        # \;^T, \,^T 等在 inline $...$ 中同样导致 KaTeX 内部错误
        content = re.sub(r'(\\[;,:\!])([\^_])', r'\1{}\2', content)

        return content
    
    def check_latex_format(self, content: str, file_path: str) -> List[Dict]:
        """
        检测LaTeX公式格式问题
        
        Args:
            content: 内容
            file_path: 文件路径
            
        Returns:
            问题列表
        """
        issues = []
        
        # 检测1: $$ 后有空格（修复后应该不会有，但保留检测）
        if re.search(r'\$\$\s+\n', content):
            issues.append({
                'file': file_path,
                'issue': 'LaTeX公式块末尾有多余空格',
                'severity': 'warning'
            })
        
        # 检测2: $$ 后存在空行（防御层：修复应先于检测运行，此处兜底）
        if re.search(r'\$\$\n\n', content):
            issues.append({
                'file': file_path,
                'issue': 'LaTeX公式块 $$ 后存在空行（公式将无法渲染）',
                'severity': 'error'
            })

        # 检测3: $$ 前存在多余空格（部分渲染器无法识别）
        if re.search(r'[ \t]+\$\$', content):
            issues.append({
                'file': file_path,
                'issue': 'LaTeX公式块 $$ 前存在多余空格',
                'severity': 'warning'
            })

        # 检测4: 公式块后没有空行（emoji 紧贴 $$）
        problematic_patterns = re.findall(r'\$\$\n(📌|📊|✏️|📝|✅|📄|🔄)', content)
        if problematic_patterns:
            issues.append({
                'file': file_path,
                'issue': f'发现{len(problematic_patterns)}处公式块后缺少空行',
                'severity': 'warning'
            })

        return issues
