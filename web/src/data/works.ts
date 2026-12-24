// 作品集数据（双语）。3 大板块 → 点击展开作品详情。
// 纯数据驱动：增删板块 / 作品只改本文件，Works.jsx 仅负责渲染。
//
// 板块字段：
//   id        唯一标识（用于 framer layoutId 共享元素动画）
//   no        编号 '01'…'05'
//   title     板块标题
//   tagline   索引行右侧一句话
//   items[]   扁平作品列表：{ name, meta?, tags?, link? }
//             点击 item 弹出全屏详情，可补充可选媒体/文案字段：
//             { image?, video?, year?, desc? }（缺省时媒体用占位、简介回退 meta/标签）
//   groups[]  分组作品（与 items 二选一）：{ heading, items: string[] }
//   awards[]  奖项 chip（可选）
//   footer    底部技术/备注一行（可选）

export interface WorkListItem {
  name: string
  meta?: string
  tags?: string[]
  link?: string
  slug?: string
}

export interface WorkGroup {
  heading: string
  items: string[]
}

export interface WorkSection {
  id: string
  no: string
  title: string
  tagline: string
  items?: WorkListItem[]
  groups?: WorkGroup[]
  awards?: string[]
  footer?: string
}

export interface WorksLang {
  title: string
  closeLabel: string
  openLabel: string
  hint: string
  awardsLabel: string
  visitLabel: string
  detailPlaceholder: string
  phImageLabel: string
  phButtonLabel: string
  countLabel: (n: number) => string
  sections: WorkSection[]
}

export const WORKS: WorksLang = {
  title: 'Works',
  closeLabel: 'Back',
  openLabel: 'Explore',
  hint: 'Keep scrolling',
  awardsLabel: 'Awards',
  visitLabel: 'Visit',
  detailPlaceholder: 'Details coming soon',
  phImageLabel: 'Image / Video',
  phButtonLabel: 'Link',
  countLabel: (n) => `${n} works`,
  sections: [
    {
      id: 'education',
      no: '01',
      title: 'Schools & study',
      tagline: 'Built for classrooms',
      items: [
        { name: 'Gosyn', meta: 'In development', tags: ['School management'], slug: 'gosyn' },
        { name: 'StudyLoop', meta: 'Live', tags: ['AI study workspace'], slug: 'studyloop' },
        { name: 'Offline classroom quiz', meta: 'Live page', tags: ['No internet needed'], slug: 'offline-quiz' },
        { name: 'EduTenant', meta: 'Prototype', slug: 'edutenant' },
      ],
    },
    {
      id: 'ai',
      no: '02',
      title: 'AI & mobile',
      tagline: 'Agents and Android',
      items: [
        { name: 'Personal AI CTO', meta: 'In development', tags: ['Overnight agents'], slug: 'ai-cto' },
        { name: 'Skim', meta: 'In development', tags: ['AI and tech news'], slug: 'skim' },
      ],
    },
    {
      id: 'local',
      no: '03',
      title: 'Local business & practice',
      tagline: 'Accra',
      items: [
        { name: 'Glorious Grooming', meta: 'First version', tags: ['Barbershop booking'], slug: 'glorious-grooming' },
        { name: 'Elene', meta: 'Website', tags: ['Baby-care store'], slug: 'elene' },
        { name: 'Terminal 3D shooter', meta: 'In progress', tags: ['Python'], slug: 'terminal-shooter' },
        { name: 'Python console programs', slug: 'python-console' },
      ],
    },
  ],
}

// 板块配图（横向画廊每张卡片左侧的整高封面）。放到 public/works/covers/ 下。
// 缺图时左栏用大编号渐变占位，放入图片后自动点亮。
export const SECTION_COVERS: Record<string, string> = {
  education: `${import.meta.env.BASE_URL}works/covers/education.jpg`,
  ai: `${import.meta.env.BASE_URL}works/covers/ai.jpg`,
  local: `${import.meta.env.BASE_URL}works/covers/local.jpg`,
}

// 统计一个板块的作品数（items 或 groups 求和），用于索引行 hover 显示
export function sectionCount(section: WorkSection): number {
  if (section.items) return section.items.length
  if (section.groups) return section.groups.reduce((n, g) => n + g.items.length, 0)
  return 0
}
