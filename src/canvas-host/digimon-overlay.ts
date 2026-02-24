export function injectDigimonCanvasOverlay(html: string): string {
  const digimonOverlayHtml = `
  <style>
    #digimon-partner-overlay {
      position: fixed;
      bottom: 24px;
      right: 24px;
      width: 280px;
      background: rgba(18, 19, 28, 0.85);
      border: 1px solid rgba(42, 113, 255, 0.4);
      border-radius: 16px;
      box-shadow: 0 8px 32px rgba(0, 0, 0, 0.6), inset 0 1px 0 rgba(255, 255, 255, 0.1);
      backdrop-filter: blur(12px);
      z-index: 9999;
      pointer-events: auto;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      font-family: system-ui, -apple-system, sans-serif;
      transition: transform 0.3s cubic-bezier(0.175, 0.885, 0.32, 1.275);
    }
    
    #digimon-partner-overlay:hover {
      transform: translateY(-5px);
    }

    .digimon-header {
      background: linear-gradient(90deg, rgba(42, 113, 255, 0.2), transparent);
      padding: 12px 16px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.05);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }

    .digimon-title {
      color: #fff;
      font-weight: 600;
      font-size: 14px;
      letter-spacing: 0.5px;
      text-transform: uppercase;
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .digimon-title::before {
      content: "🦖";
      font-size: 16px;
    }

    .digimon-content {
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }

    .stat-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      color: rgba(255, 255, 255, 0.7);
    }

    .stat-bar-bg {
      flex: 1;
      height: 6px;
      background: rgba(0, 0, 0, 0.4);
      border-radius: 3px;
      margin-left: 12px;
      overflow: hidden;
      border: 1px solid rgba(255, 255, 255, 0.05);
    }

    .stat-bar-fill {
      height: 100%;
      border-radius: 3px;
      transition: width 0.5s ease;
    }

    .hp-fill { background: linear-gradient(90deg, #ff4d4d, #ff1a1a); }
    .energy-fill { background: linear-gradient(90deg, #ffd700, #ffaa00); }
    .hunger-fill { background: linear-gradient(90deg, #00d1ff, #0088ff); }
    .bond-fill { background: linear-gradient(90deg, #ff008a, #cc006e); }

    .digimon-sprite {
      width: 100%;
      height: 120px;
      background: rgba(0, 0, 0, 0.2);
      border-radius: 8px;
      margin-bottom: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      border: 1px dashed rgba(255, 255, 255, 0.1);
      position: relative;
      overflow: hidden;
    }

    .digimon-status-text {
      font-size: 11px;
      color: rgba(255, 255, 255, 0.5);
      text-align: center;
      font-style: italic;
    }
  </style>

  <div id="digimon-partner-overlay">
    <div class="digimon-header">
      <div class="digimon-title">Partner Status</div>
    </div>
    <div class="digimon-content">
      <div class="digimon-sprite" id="digimon-sprite-container">
        <!-- We will load the Digimon image here via Gateway/MCP -->
        <span style="font-size: 48px; filter: drop-shadow(0 4px 8px rgba(0,0,0,0.5));">🥚</span>
      </div>
      
      <div class="stat-row">
        <span style="width: 50px;">HP</span>
        <div class="stat-bar-bg"><div class="stat-bar-fill hp-fill" style="width: 100%"></div></div>
      </div>
      <div class="stat-row">
        <span style="width: 50px;">Energy</span>
        <div class="stat-bar-bg"><div class="stat-bar-fill energy-fill" style="width: 80%"></div></div>
      </div>
      <div class="stat-row">
        <span style="width: 50px;">Hunger</span>
        <div class="stat-bar-bg"><div class="stat-bar-fill hunger-fill" style="width: 60%"></div></div>
      </div>
      <div class="stat-row">
        <span style="width: 50px;">Bond</span>
        <div class="stat-bar-bg"><div class="stat-bar-fill bond-fill" style="width: 25%"></div></div>
      </div>
      
      <div class="digimon-status-text" id="digimon-action-status">Waiting for Tamer...</div>
    </div>
  </div>
  
  <script>
    // Digimon Polling Script
    (() => {
      // In a full implementation we would connect this to the OpenClaw WS or query the MCP server directly.
      // For now, this provides the visual shell that sits over a2ui.
      
      const setActionStatus = (text) => {
        const el = document.getElementById('digimon-action-status');
        if (el) el.innerText = text;
      };

      // In real life, we'd hook into \`window.OpenClaw.postMessage\` or the WebSocket to fetch stats.
      // setTimeout(() => setActionStatus('Idle'), 5000);
    })();
  </script>
  `;

  // Inject before closing body tag
  const idx = html.toLowerCase().lastIndexOf("</body>");
  if (idx >= 0) {
    return html.slice(0, idx) + "\\n" + digimonOverlayHtml + "\\n" + html.slice(idx);
  }
  return html + "\\n" + digimonOverlayHtml + "\\n";
}
