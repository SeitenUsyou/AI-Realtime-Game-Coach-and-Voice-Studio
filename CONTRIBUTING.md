# 参与开发 · Contributing

Use Python 3.10+ and run `python -B -m unittest discover -s tests -v` and `node --check web/app.js`. The runtime has no pip dependencies.

- Include a short reproduction with fictional inputs, expected behavior and actual behavior.
- Keep game integrations optional. Only use data that the player is entitled to see. Do not add input automation, background screen capture or credentials.
- Keep adapters on loopback. Add tests for stale responses, unavailable engines and malformed events.
- Do not commit voice samples, screenshots of matches, player identifiers, model weights, private logs or access tokens.
- Keep the default keys Q W E R and D F. Test swaps as simultaneous substitutions.
- By contributing original changes, you agree to publish them under the project's MIT license.

提问题时请写明系统、运行方式和复现步骤。用虚构数据替换真实人物、对局与音频。修改键位、播报节奏、导入格式时，请附对应的离线测试。
