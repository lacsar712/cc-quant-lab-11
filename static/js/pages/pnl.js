import { api } from "../api.js";
import { fmtNum } from "../chart.js";

export const PnlPanel = {
  name: "PnlPanel",
  data() {
    return { rows: [], settling: false, rejected: 0, dirty: 0 };
  },
  async mounted() {
    await this.load();
  },
  template: `
  <section>
    <h2>盈亏日结</h2>
    <p v-if="rejected || dirty" class="off-reject-note">
      <strong>停用联拒</strong>
      停用策开批已拒 {{ rejected }} 次，脏批 {{ dirty }} 条已沉冷档，均不入日结统计
    </p>
    <button :disabled="settling" @click="settle">生成当日日结</button>
    <table class="data-table" style="margin-top:0.75rem">
      <thead>
        <tr><th>交易日</th><th>实现盈亏</th><th>浮动盈亏</th><th>手续费</th><th>净盈亏</th><th>收盘权益</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td>{{ r.交易日 }}</td>
          <td class="num">{{ fmt(r.实现盈亏) }}</td>
          <td class="num">{{ fmt(r.浮动盈亏) }}</td>
          <td class="num">{{ fmt(r.手续费合计) }}</td>
          <td class="num">{{ fmt(r.净盈亏) }}</td>
          <td class="num">{{ fmt(r.收盘权益) }}</td>
        </tr>
      </tbody>
    </table>
  </section>
  `,
  methods: {
    fmt: fmtNum,
    async load() {
      const data = await api.pnlDaily();
      this.rows = data.items || [];
      try {
        const ov = await api.overview();
        const counts = ov.counts || {};
        this.rejected = counts["回测拦截"] || 0;
        this.dirty = counts["回测脏批"] || 0;
      } catch (e) {
        this.rejected = 0;
        this.dirty = 0;
      }
    },
    async settle() {
      this.settling = true;
      try {
        await api.pnlSettle();
        await this.load();
      } finally {
        this.settling = false;
      }
    },
  },
};
