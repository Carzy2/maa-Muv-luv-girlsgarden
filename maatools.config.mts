import type { FullConfig } from '@nekosu/maa-tools'

const config: FullConfig = {
  cwd: import.meta.dirname,
  // 固定检查器使用的 MaaFramework 版本：latest(6.x) 在无 GPU 的 ubuntu runner 上
  // 初始化 WebGPU 推理会失败 (No supported adapters)，v5 默认走 CPU
  maaVersion: '5.16.1',
  interfacePath: 'assets/interface.json',
  check: {
    override: {
      // 忽略 mpe-config 带来的报错
      // ignore warning caused by mpe-config
      // 'mpe-config': 'ignore'
    }
  }
}

export default config
