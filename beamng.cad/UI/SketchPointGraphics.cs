using System;
using System.Drawing;
using System.Runtime.InteropServices;

namespace BeamNG.Cad.UI
{
    // Called with SolidWorks' own framebuffer and context current.
    internal sealed class SketchPointGraphics
    {
        internal enum MarkerShape { Dot, Parent, Child }

        internal const float Radius = 6;
        private const float ParentRadius = 10;
        private const int VerticesPerDot = 6, ValuesPerVertex = 6;
        private const uint ArrayBuffer = 0x8892, Float = 0x1406;
        private const uint DepthTest = 0x0B71, CullFace = 0x0B44, StencilTest = 0x0B90;
        private const uint RasterizerDiscard = 0x8C89, Blend = 0x0BE2;
        private static readonly float[] Corners = { -1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1 };
        private static readonly uint[] Tests = { DepthTest, CullFace, StencilTest, RasterizerDiscard };
        private const string VertexSource = @"#version 330 core
layout(location=0) in vec2 pixelPosition;
layout(location=1) in vec2 corner;
layout(location=2) in float selected;
layout(location=3) in float markerShape;
out vec2 positionInDot;
flat out float isSelected;
flat out float shape;
void main() {
    gl_Position=vec4(pixelPosition,0.0,1.0);
    positionInDot=corner;
    isSelected=selected;
    shape=markerShape;
}";
        private const string FragmentSource = @"#version 330 core
in vec2 positionInDot;
flat in float isSelected;
flat in float shape;
out vec4 colour;
void main() {
    vec3 edge=isSelected>0.5 ? vec3(1.0) : vec3(0.07);
    if(shape>1.5) {
        float distance=abs(positionInDot.x)+abs(positionInDot.y);
        if(distance>1.0) discard;
        colour=vec4(distance<0.78 ? vec3(1.0,0.68,0.1) : edge,1.0);
        return;
    }
    if(shape>0.5) {
        float distance=length(positionInDot);
        if(distance>1.0 || distance<0.66) discard;
        colour=vec4(distance>0.73 && distance<0.91 ? vec3(0.13,0.62,1.0) : edge,1.0);
        return;
    }
    float distanceSquared=dot(positionInDot,positionInDot);
    if(distanceSquared>1.0) discard;
    vec3 fill=isSelected>0.5 ? vec3(0.0,0.75,1.0) : vec3(1.0,0.64,0.0);
    colour=vec4(distanceSquared<0.7 ? fill : vec3(0.07),1.0);
}";

        [DllImport("opengl32.dll")] internal static extern IntPtr wglGetCurrentContext();
        [DllImport("opengl32.dll")] private static extern void glGetIntegerv(uint name, out int value);
        [DllImport("opengl32.dll")] private static extern byte glIsEnabled(uint capability);
        [DllImport("opengl32.dll")] private static extern void glEnable(uint capability);
        [DllImport("opengl32.dll")] private static extern void glDisable(uint capability);
        [StructLayout(LayoutKind.Sequential)]
        private struct ClientRect { public int Left, Top, Right, Bottom; }
        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr handle, out ClientRect rect);

        internal static Size ClientSize(IntPtr handle) => GetClientRect(handle, out var rect)
            ? new Size(rect.Right - rect.Left, rect.Bottom - rect.Top) : Size.Empty;
        [UnmanagedFunctionPointer(CallingConvention.Winapi)]
        private delegate void VertexPointer(uint index, int size, uint type, byte normalized, int stride, IntPtr offset);
        [UnmanagedFunctionPointer(CallingConvention.Winapi)]
        private delegate byte IsIndexedEnabled(uint target, uint index);

        private readonly IntPtr context;
        private readonly PreviewGl.Delete deleteBuffers, deleteArrays;
        private readonly PreviewGl.ObjectCall deleteProgram, useProgram, bindArray;
        private readonly PreviewGl.Bind bindBuffer, enableIndexed, disableIndexed;
        private readonly PreviewGl.BufferDataCall bufferData;
        private readonly PreviewGl.DrawCall drawArrays;
        private readonly IsIndexedEnabled isIndexedEnabled;
        private uint buffer, array, program;
        private float[] vertices = Array.Empty<float>();

        internal SketchPointGraphics()
        {
            context = wglGetCurrentContext();
            if (context == IntPtr.Zero) throw new NotSupportedException("SolidWorks has no current OpenGL context for sketch markers.");
            deleteBuffers = PreviewGl.Load<PreviewGl.Delete>("glDeleteBuffers");
            deleteArrays = PreviewGl.Load<PreviewGl.Delete>("glDeleteVertexArrays");
            deleteProgram = PreviewGl.Load<PreviewGl.ObjectCall>("glDeleteProgram");
            useProgram = PreviewGl.Load<PreviewGl.ObjectCall>("glUseProgram");
            bindArray = PreviewGl.Load<PreviewGl.ObjectCall>("glBindVertexArray");
            bindBuffer = PreviewGl.Load<PreviewGl.Bind>("glBindBuffer");
            bufferData = PreviewGl.Load<PreviewGl.BufferDataCall>("glBufferData");
            drawArrays = PreviewGl.Load<PreviewGl.DrawCall>("glDrawArrays");
            isIndexedEnabled = PreviewGl.Load<IsIndexedEnabled>("glIsEnabledi");
            enableIndexed = PreviewGl.Load<PreviewGl.Bind>("glEnablei");
            disableIndexed = PreviewGl.Load<PreviewGl.Bind>("glDisablei");
            glGetIntegerv(0x85B5, out var previousArray);
            glGetIntegerv(0x8894, out var previousBuffer);
            try
            {
                program = LinkProgram();
                PreviewGl.Load<PreviewGl.Generate>("glGenVertexArrays")(1, out array);
                PreviewGl.Load<PreviewGl.Generate>("glGenBuffers")(1, out buffer);
                if (array == 0 || buffer == 0) throw new InvalidOperationException("Could not allocate sketch marker graphics.");
                bindArray(array);
                bindBuffer(ArrayBuffer, buffer);
                var attribute = PreviewGl.Load<VertexPointer>("glVertexAttribPointer");
                var enable = PreviewGl.Load<PreviewGl.ObjectCall>("glEnableVertexAttribArray");
                const int stride = ValuesPerVertex * sizeof(float);
                attribute(0, 2, Float, 0, stride, IntPtr.Zero);
                attribute(1, 2, Float, 0, stride, new IntPtr(2 * sizeof(float)));
                attribute(2, 1, Float, 0, stride, new IntPtr(4 * sizeof(float)));
                attribute(3, 1, Float, 0, stride, new IntPtr(5 * sizeof(float)));
                enable(0); enable(1); enable(2); enable(3);
            }
            catch
            {
                Release();
                throw;
            }
            finally
            {
                bindArray((uint)previousArray);
                bindBuffer(ArrayBuffer, (uint)previousBuffer);
            }
        }

        internal bool IsCurrent => context == wglGetCurrentContext();

        internal static float MarkerRadius(MarkerShape shape) => shape == MarkerShape.Parent ? ParentRadius : Radius;

        internal void Draw(PointF[] positions, bool[] selected, int count, Size size) =>
            Draw(positions, selected, null, count, size);

        internal void Draw(PointF[] positions, bool[] selected, MarkerShape[] shapes, int count, Size size)
        {
            if (count == 0) return;
            var length = count * VerticesPerDot * ValuesPerVertex;
            if (vertices.Length < length) vertices = new float[length];
            var offset = 0;
            for (var dot = 0; dot < count; dot++)
            {
                var shape = shapes?[dot] ?? MarkerShape.Dot;
                var radius = MarkerRadius(shape);
                for (var corner = 0; corner < Corners.Length; corner += 2)
                {
                    var x = Corners[corner];
                    var y = Corners[corner + 1];
                    vertices[offset++] = 2 * (positions[dot].X + x * radius) / size.Width - 1;
                    vertices[offset++] = 1 - 2 * (positions[dot].Y + y * radius) / size.Height;
                    vertices[offset++] = x;
                    vertices[offset++] = y;
                    vertices[offset++] = selected[dot] ? 1 : 0;
                    vertices[offset++] = (float)shape;
                }
            }
            glGetIntegerv(0x8B8D, out var previousProgram);
            glGetIntegerv(0x85B5, out var previousArray);
            glGetIntegerv(0x8894, out var previousBuffer);
            var enabled = 0;
            for (var i = 0; i < Tests.Length; i++)
                if (glIsEnabled(Tests[i]) != 0) enabled |= 1 << i;
            var blend = isIndexedEnabled(Blend, 0) != 0;
            var data = GCHandle.Alloc(vertices, GCHandleType.Pinned);
            try
            {
                for (var i = 0; i < Tests.Length; i++)
                    if ((enabled & (1 << i)) != 0) glDisable(Tests[i]);
                if (blend) disableIndexed(Blend, 0);
                useProgram(program);
                bindArray(array);
                bindBuffer(ArrayBuffer, buffer);
                bufferData(ArrayBuffer, new IntPtr(length * sizeof(float)), data.AddrOfPinnedObject(), 0x88E0);
                drawArrays(4, 0, count * VerticesPerDot);
            }
            finally
            {
                data.Free();
                bindArray((uint)previousArray);
                bindBuffer(ArrayBuffer, (uint)previousBuffer);
                useProgram((uint)previousProgram);
                if (blend) enableIndexed(Blend, 0);
                for (var i = 0; i < Tests.Length; i++)
                    if ((enabled & (1 << i)) != 0) glEnable(Tests[i]);
            }
        }

        internal bool Release()
        {
            if (!IsCurrent) return false;
            if (buffer != 0) { deleteBuffers(1, ref buffer); buffer = 0; }
            if (array != 0) { deleteArrays(1, ref array); array = 0; }
            if (program != 0) { deleteProgram(program); program = 0; }
            return true;
        }

        private uint LinkProgram()
        {
            var create = PreviewGl.Load<PreviewGl.CreateProgramCall>("glCreateProgram");
            var attach = PreviewGl.Load<PreviewGl.AttachCall>("glAttachShader");
            var link = PreviewGl.Load<PreviewGl.ObjectCall>("glLinkProgram");
            var status = PreviewGl.Load<PreviewGl.GetIntegerCall>("glGetProgramiv");
            var deleteShader = PreviewGl.Load<PreviewGl.ObjectCall>("glDeleteShader");
            uint vertex = 0, fragment = 0, linked = 0;
            try
            {
                vertex = CompileShader(0x8B31, VertexSource);
                fragment = CompileShader(0x8B30, FragmentSource);
                linked = create();
                attach(linked, vertex);
                attach(linked, fragment);
                link(linked);
                status(linked, 0x8B82, out var successful);
                if (successful == 0) throw new NotSupportedException("SolidWorks could not link the sketch marker shader.");
                return linked;
            }
            catch
            {
                if (linked != 0) deleteProgram(linked);
                throw;
            }
            finally
            {
                if (vertex != 0) deleteShader(vertex);
                if (fragment != 0) deleteShader(fragment);
            }
        }

        private static uint CompileShader(uint type, string source)
        {
            var create = PreviewGl.Load<PreviewGl.CreateShaderCall>("glCreateShader");
            var load = PreviewGl.Load<PreviewGl.ShaderSourceCall>("glShaderSource");
            var compile = PreviewGl.Load<PreviewGl.ObjectCall>("glCompileShader");
            var status = PreviewGl.Load<PreviewGl.GetIntegerCall>("glGetShaderiv");
            var delete = PreviewGl.Load<PreviewGl.ObjectCall>("glDeleteShader");
            var shader = create(type);
            try
            {
                load(shader, 1, new[] { source }, new[] { source.Length });
                compile(shader);
                status(shader, 0x8B81, out var successful);
                if (successful == 0) throw new NotSupportedException("SolidWorks could not compile the sketch marker shader.");
                return shader;
            }
            catch
            {
                if (shader != 0) delete(shader);
                throw;
            }
        }
    }
}
