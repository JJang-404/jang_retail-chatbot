/** 장비 그림 미리보기 진입점(개발용, 라우터·빌드 대상 아님) — /src/dev/preview.html?state=normal|anomaly|down */
import { createApp } from 'vue'
import DiagramPreview from './DiagramPreview.vue'
import '../styles/base.css'
import '../styles/comm.css'

createApp(DiagramPreview).mount('#app')
