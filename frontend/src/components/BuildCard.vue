<script setup lang="ts">
import type { HardwarePart, PriceReport, CompatibilityReport } from '../api/client'

defineProps<{
  build: HardwarePart[]
  priceReport?: PriceReport
  compatibilityReport?: CompatibilityReport
}>()
</script>

<template>
  <div class="build-card">
    <div class="build-title">配置清单</div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>类别</th>
            <th>型号</th>
            <th>价格</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(p, i) in build" :key="i">
            <td class="cat">{{ p.category || '-' }}</td>
            <td>{{ p.name || '-' }}</td>
            <td class="price">{{ Number(p.price ?? 0).toFixed(0) }}元</td>
          </tr>
        </tbody>
        <tfoot>
          <tr>
            <td colspan="2" class="total-label">合计</td>
            <td class="total-val">{{ Number(priceReport?.total_price ?? 0).toFixed(0) }}元</td>
          </tr>
        </tfoot>
      </table>
    </div>
    <div class="compat-row">
      <span :class="['compat-badge', compatibilityReport?.passed ? 'pass' : 'fail']">
        {{ compatibilityReport?.passed ? '兼容通过' : '存在兼容问题' }}
      </span>
    </div>
    <ul v-if="compatibilityReport?.issues?.length" class="compat-list issues">
      <li v-for="i in compatibilityReport!.issues" :key="i">{{ i }}</li>
    </ul>
    <ul v-if="compatibilityReport?.warnings?.length" class="compat-list warnings">
      <li v-for="w in compatibilityReport!.warnings" :key="w">{{ w }}</li>
    </ul>
  </div>
</template>