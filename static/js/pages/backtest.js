import { api } from "../api.js";
import { drawEquityLine, fmtNum } from "../chart.js";

export const BacktestPanel = {
  name: "BacktestPanel",
  props: { symbolId: Number, strategyId: Number },
  emits: ["toast"],
  data() {
    return {
      batches: [],
      rejections: [],
      strategies: [],
      equity: [],
      capital: 1000000,
      loading: false,
      selectedBatch: null,
    };
  },
  computed: {
    strategy() {
      return this.strategies.find((s) => s.id === this.strategyId) || null;
    },
    strategyStopped() {
      return !!this.strategy && this.strategy.状态 === "停用";
    },
    rejectReason() {
      if (!this.strategyStopped || !this.strategy) return "";
      return `停用策略联拒开批：策略「${this.strategy.名称}」已停用，已拒`;
    },
  },
  async mounted() {
    await this.reload();
  },
  template: `
  <section>
    <h2>回测批</h2>
    <div v-if="strategyStopped" class="off-reject-note">
      <strong>停用联拒</strong>
      <span>{{ rejectReason }}</span>
    </div>
    <div class="sim-bar">
      <label>起始资金<input class="num" type="number" v-model.number="capital" /></label>
      <button :disabled="loading || !symbolId || !strategyId || strategyStopped" @click="run">运行回测批</button>
      <span v-if="!symbolId || !strategyId">请先在研究台选择品种与策略</span>
      <span v-else-if="strategyStopped" class="alert-warn">该策略已停用，开批入口联拒</span>
      <span v-else>当前策略：{{ strategy && strategy.名称 }}[{{ strategy && strategy.状态 }}]</span>
    </div>
    <table class="data-table" style="margin-top:0.75rem">
      <thead>
        <tr><th>批次号</th><th>策略</th><th>品种</th><th>起始</th><th>结束</th><th>胜率</th><th>回撤</th><th>统计</th><th></th></tr>
      </thead>
      <tbody>
        <tr v-for="b in batches" :key="b.id" :class="{ 'dirty-row': b.脏批 }">
          <td class="num">{{ b.批次号 }}</td>
          <td>
            {{ b.策略名 }}
            <span v-if="b.策略状态 === '停用'" class="off-tag">停用</span>
            <span v-if="b.脏批" class="alert-warn">脏批</span>
          </td>
          <td>{{ b.品种代码 }}</td>
          <td class="num">{{ fmt(b.起始资金) }}</td>
          <td class="num">{{ fmt(b.结束资金) }}</td>
          <td class="num">{{ pct(b.胜率) }}</td>
          <td class="num">{{ pct(b.最大回撤) }}</td>
          <td>{{ b.计入统计 ? "计入" : "不入统计" }}</td>
          <td><button @click="loadCurve(b.id)">曲线</button></td>
        </tr>
        <tr v-if="!batches.length"><td colspan="9">暂无回测批</td></tr>
      </tbody>
    </table>
    <div v-if="batches.some((b) => b.脏批)" class="off-reject-note">
      <strong>脏批拒回刷</strong>
      <span>{{ batches.find((b) => b.脏批).拒因 }}</span>
    </div>
    <h3>停用联拒账册</h3>
    <table class="data-table">
      <thead><tr><th>时刻</th><th>策略</th><th>品种</th><th>拒因</th></tr></thead>
      <tbody>
        <tr v-for="r in rejections" :key="r.id">
          <td>{{ r.请求时刻 }}</td>
          <td class="num">{{ r.策略_id }}</td>
          <td class="num">{{ r.品种_id }}</td>
          <td class="alert-warn">{{ r.拒因 }}</td>
        </tr>
        <tr v-if="!rejections.length"><td colspan="4">暂无停用联拒记录</td></tr>
      </tbody>
    </table>
    <div class="chart-box" ref="eqBox" style="min-height:220px;margin-top:0.75rem"></div>
  </section>
  `,
  methods: {
    fmt: fmtNum,
    pct(v) {
      if (v === null || v === undefined) return "—";
      return (Number(v) * 100).toFixed(2) + "%";
    },
    async reload() {
      const [data, strat] = await Promise.all([api.backtestBatches(), api.strategies()]);
      this.batches = data.items || [];
      this.rejections = data.rejections || [];
      this.strategies = strat.items || [];
    },
    async run() {
      this.loading = true;
      try {
        const res = await api.runBacktest({
          strategy_id: this.strategyId,
          symbol_id: this.symbolId,
          capital: this.capital,
        });
        this.$emit("toast", `批次 ${res.batch_code} 完成，终值 ${fmtNum(res.end_capital)}`);
        await this.reload();
        await this.loadCurve(res.batch_id);
      } catch (e) {
        this.$emit("toast", e.message);
        await this.reload();
      } finally {
        this.loading = false;
      }
    },
    async loadCurve(id) {
      this.selectedBatch = id;
      const data = await api.batchEquity(id);
      this.equity = data.points || [];
      drawEquityLine(this.$refs.eqBox, this.equity, 720, 220);
    },
  },
};
